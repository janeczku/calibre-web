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
import contextvars
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

from tornado.wsgi import WSGIContainer
import tornado

from tornado import httputil
from tornado.ioloop import IOLoop
from tornado.iostream import StreamClosedError
from tornado.log import access_log, app_log

from typing import Any, Dict, Text

# Body bytes are pulled from the app and written to the socket in batches of this size
STREAM_WRITE_BATCH_BYTES = 256 * 1024
WSGI_WORKER_SHUTDOWN_TIMEOUT_SECONDS = 1


def _pull_body(
    body: Iterator[bytes],
    written: list[bytes],
    limit: int,
    wsgi_state: dict[str, Any] | None = None,
) -> tuple[bytes, bool]:
    # Runs in a worker thread. Returns about `limit` bytes in order, with write() data ahead of the chunk it preceded.
    out = bytearray()
    while True:
        if written:
            out += b"".join(written)
            written.clear()
        try:
            chunk = next(body)
        except StopIteration:
            if written:
                out += b"".join(written)
                written.clear()
            return bytes(out), True
        if written:
            out += b"".join(written)
            written.clear()
        out += chunk
        if wsgi_state is not None and "status" in wsgi_state:
            return bytes(out), False
        if len(out) >= limit:
            return bytes(out), False


class MyWSGIContainer(WSGIContainer):

    def __init__(self, wsgi_application, executor=None):
        super().__init__(wsgi_application, executor=executor)
        self.body_executor = ThreadPoolExecutor(thread_name_prefix="wsgi-body")
        if executor is None:
            # Use asyncio's default ThreadPoolExecutor instead of the base
            # class's synchronous DummyExecutor so requests do not block the
            # IOLoop and wsgi.multithread reflects the worker-thread model.
            self.executor = None

    def __call__(self, request: httputil.HTTPServerRequest) -> None:
        IOLoop.current().spawn_callback(self._stream_response, request)

    async def _stream_response(self, request: httputil.HTTPServerRequest) -> None:
        connection = request.connection
        assert connection is not None

        loop = asyncio.get_running_loop()
        # One context for the whole request: Flask keeps its request state in contextvars.
        context = contextvars.copy_context()

        async def run(func: Callable[..., Any], *args: Any) -> Any:
            # Each step is a short job in a worker thread; the event loop writes to the socket between steps
            return await loop.run_in_executor(self.executor, context.run, func, *args)

        async def run_body(func: Callable[..., Any], *args: Any) -> Any:
            return await loop.run_in_executor(self.body_executor, context.run, func, *args)

        wsgi_state: dict[str, Any] = {}
        written_chunks: list[bytes] = []

        def start_response(
            status: str,
            headers: list[tuple[str, str]],
            exc_info: Any | None = None,
        ) -> Callable[[bytes], Any]:
            wsgi_state["status"] = status
            wsgi_state["headers"] = headers
            return written_chunks.append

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

        app_response: Any = None
        status_code: int | None = None
        headers_sent = False
        try:
            app_response = await run(self.wsgi_application, environ, start_response)
            body: Iterator[bytes] = await run(iter, app_response)
            body_started = False
            first_data = b""
            body_ended = False

            # PEP 3333 allows start_response to be called lazily from the first
            # body chunk, but a HEAD response must not pull the body to find it.
            if "status" not in wsgi_state and request.method != "HEAD":
                first_data, body_ended = await run_body(
                    _pull_body, body, written_chunks, STREAM_WRITE_BATCH_BYTES, wsgi_state
                )
                body_started = True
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
            if close_after_body:
                # Tornado advertises Keep-Alive for HTTP/1.0 keep-alive requests, but
                # the connection must close to delimit this unsized body.
                request.headers["Connection"] = "close"
                headers = [(key, value) for (key, value) in headers if key.lower() != "connection"]
                headers.append(("Connection", "close"))

            start_line = httputil.ResponseStartLine("HTTP/1.1", status_code, reason)
            header_obj = httputil.HTTPHeaders()
            for key, value in headers:
                header_obj.add(key, value)
            await connection.write_headers(start_line, header_obj)
            headers_sent = True

            if body_allowed:
                if not body_started:
                    first_data, body_ended = await run_body(
                        _pull_body, body, written_chunks, STREAM_WRITE_BATCH_BYTES
                    )
                await self._send_body(connection, run_body, body, written_chunks,
                                      first_data, body_ended, declared_length)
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
            if hasattr(app_response, "close"):
                try:
                    close_task = asyncio.create_task(run_body(app_response.close))
                    await asyncio.wait_for(
                        asyncio.shield(close_task),
                        WSGI_WORKER_SHUTDOWN_TIMEOUT_SECONDS,
                    )
                except asyncio.TimeoutError:
                    app_log.warning("Timed out waiting for WSGI response to close for %s", request.uri)
                except Exception:
                    app_log.exception("Error closing WSGI response for %s", request.uri)
            if status_code is not None:
                self._log(status_code, request, environ)

    async def _send_body(
        self,
        connection: Any,
        run: Callable[..., Any],
        body: Any,
        written_chunks: list[bytes],
        first_data: bytes,
        body_ended: bool,
        declared_length: int | None,
    ) -> None:
        sent = 0
        data, ended = first_data, body_ended
        while True:
            if data:
                sent += len(data)
                if declared_length is not None and sent > declared_length:
                    raise RuntimeError(f"WSGI body exceeds declared Content-Length {declared_length}")
                await connection.write(data)
            if ended:
                break
            data, ended = await run(_pull_body, body, written_chunks, STREAM_WRITE_BATCH_BYTES)
        if declared_length is not None and sent != declared_length:
            raise RuntimeError(f"WSGI body is {sent} bytes, but Content-Length declared {declared_length}")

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
        ip = environ.get("REMOTE_ADDR") or request.remote_ip
        summary = (
            request.method  # type: ignore[operator]
            + " "
            + request.uri
            + " ("
            + ip
            + ")"
        )
        log_method("%d %s %.2fms", status_code, summary, request_time)
