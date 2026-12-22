# -*- coding: utf-8 -*-

#  This file is part of the Calibre-Web (https://github.com/janeczku/calibre-web)
#    Copyright (C) 2022 OzzieIsaacs
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program. If not, see <http://www.gnu.org/licenses/>.

import asyncio

from tornado.wsgi import WSGIContainer
import tornado

from tornado import httputil
from tornado.ioloop import IOLoop
from tornado.iostream import StreamClosedError
from tornado.log import access_log, app_log

from typing import Callable, Any, Dict, Iterable, Iterator, Text

# Small body chunks are coalesced into writes of this size to limit per-chunk overhead
STREAM_WRITE_BATCH_BYTES = 256 * 1024


def _wsgi_body(first_chunk: bytes | None, chunks: Iterator[bytes], written_chunks: list[bytes]) -> Iterator[bytes]:
    # write() data is sent before the iterable chunk that follows it
    def drain() -> Iterator[bytes]:
        while written_chunks:
            yield written_chunks.pop(0)

    yield from drain()
    if first_chunk:
        yield first_chunk
    for chunk in chunks:
        yield from drain()
        yield chunk
    yield from drain()

class MyWSGIContainer(WSGIContainer):

    def __call__(self, request: httputil.HTTPServerRequest) -> None:
        IOLoop.current().spawn_callback(self._stream_response, request)

    async def _stream_response(self, request: httputil.HTTPServerRequest) -> None:
        connection = request.connection
        assert connection is not None
        wsgi_state: dict[str, Any] = {}
        # Bytes passed to the write() callable, sent ahead of the body iterable's chunks
        written_chunks: list[bytes] = []

        def start_response(
            status: str,
            headers: list[tuple[str, str]],
            exc_info: Any | None = None,
        ) -> Callable[[bytes], Any]:
            wsgi_state["status"] = status
            wsgi_state["headers"] = headers
            return written_chunks.append

        app_response: Any = None
        status_code: int | None = None
        headers_sent = False
        try:
            environ = MyWSGIContainer.environ(self, request)
        except ValueError:
            # Malformed request line or Host header
            try:
                await connection.write_headers(
                    httputil.ResponseStartLine("HTTP/1.1", 400, "Bad Request"),
                    httputil.HTTPHeaders({"Content-Length": "0"}),
                )
                connection.finish()
            except StreamClosedError:
                pass
            return
        try:
            # The app runs in a worker thread so a slow request (e.g. a calibredb export) does not stall other streams
            app_response, body_chunks, first_chunk = await IOLoop.current().run_in_executor(
                None, self._run_app, environ, start_response)
            if "status" not in wsgi_state:
                raise RuntimeError("WSGI app did not call start_response")
            status_code_str, reason = wsgi_state["status"].split(" ", 1)
            status_code = int(status_code_str)
            headers = list(wsgi_state["headers"])
            header_names = {k.lower() for (k, _v) in headers}
            declared_length: int | None = None
            if "content-length" in header_names:
                declared_length = int(next(v for (k, v) in headers if k.lower() == "content-length"))
            if status_code != 304 and "content-type" not in header_names:
                headers.append(("Content-Type", "text/html; charset=UTF-8"))
            if "server" not in header_names:
                headers.append(("Server", f"TornadoServer/{tornado.version}"))
            # Without Content-Length an HTTP/1.0 body is delimited only by connection close
            body_allowed = status_code not in (204, 304) and status_code >= 200 and request.method != "HEAD"
            close_after_body = body_allowed and declared_length is None and request.version == "HTTP/1.0"

            start_line = httputil.ResponseStartLine("HTTP/1.1", status_code, reason)
            header_obj = httputil.HTTPHeaders()
            for key, value in headers:
                header_obj.add(key, value)
            await connection.write_headers(start_line, header_obj)
            headers_sent = True

            if body_allowed:
                body = _wsgi_body(first_chunk, body_chunks, written_chunks)
                await self._stream_body(connection, body, declared_length)
            connection.finish()
            if close_after_body:
                connection.close()
        except StreamClosedError:
            # The client went away; nothing more can be sent on this connection.
            pass
        except Exception:
            app_log.exception("Error while streaming WSGI response for %s", request.uri)
            if headers_sent:
                # Headers already promised a length or chunked body: close so the client sees a truncated transfer
                connection.close()
            else:
                status_code = 500
                try:
                    await connection.write_headers(
                        httputil.ResponseStartLine("HTTP/1.1", 500, "Internal Server Error"),
                        httputil.HTTPHeaders({"Content-Length": "0"}),
                    )
                    connection.finish()
                except StreamClosedError:
                    pass
        finally:
            if status_code is not None:
                self._log(status_code, request, environ)
            if hasattr(app_response, "close"):
                app_response.close()

    def _run_app(self, environ: Dict[Text, Any], start_response: Callable[..., Any]) -> tuple[Any, Iterator[bytes], bytes | None]:
        app_response = self.wsgi_application(environ, start_response)
        # PEP 3333 allows start_response to be called lazily from the first body chunk, so pull until one arrives
        body_chunks = iter(app_response)
        for chunk in body_chunks:
            if chunk:
                return app_response, body_chunks, chunk
        return app_response, body_chunks, None

    async def _stream_body(self, connection: Any, body: Iterable[bytes], declared_length: int | None) -> None:
        sent = 0
        pending = bytearray()
        for chunk in body:
            if not chunk:
                continue
            pending += chunk
            if len(pending) >= STREAM_WRITE_BATCH_BYTES:
                sent += len(pending)
                if declared_length is not None and sent > declared_length:
                    raise RuntimeError(f"WSGI body exceeds declared Content-Length {declared_length}")
                await connection.write(bytes(pending))
                await asyncio.sleep(0)
                pending.clear()
        sent += len(pending)
        if declared_length is not None and sent != declared_length:
            raise RuntimeError(f"WSGI body is {sent} bytes, but Content-Length declared {declared_length}")
        if pending:
            await connection.write(bytes(pending))
            await asyncio.sleep(0)

    def environ(self, request: httputil.HTTPServerRequest) -> Dict[Text, Any]:
        environ = WSGIContainer.environ(self, request)
        environ['RAW_URI'] = request.path
        return environ

    def _log(self, status_code: int, request: httputil.HTTPServerRequest, environ: Dict[Text, Any]) -> None:
        if status_code < 400:
            log_method = access_log.info
        elif status_code < 500:
            log_method = access_log.warning
        else:
            log_method = access_log.error
        request_time = 1000.0 * request.request_time()
        assert request.method is not None
        assert request.uri is not None
        ip = environ.get("HTTP_FORWARD_FOR", None) or request.remote_ip
        summary = (
            request.method  # type: ignore[operator]
            + " "
            + request.uri
            + " ("
            + ip
            + ")"
        )
        log_method("%d %s %.2fms", status_code, summary, request_time)
