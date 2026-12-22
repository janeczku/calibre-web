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
import concurrent.futures
import contextvars
import threading

from tornado.wsgi import WSGIContainer
import tornado

from tornado import httputil
from tornado.ioloop import IOLoop
from tornado.iostream import StreamClosedError
from tornado.log import access_log, app_log

from typing import Callable, Any, Dict, Iterable, Text

# Small body chunks are coalesced into writes of this size to limit per-chunk overhead
STREAM_WRITE_BATCH_BYTES = 256 * 1024
WSGI_WORKER_SHUTDOWN_TIMEOUT_SECONDS = 1


class MyWSGIContainer(WSGIContainer):

    def __call__(self, request: httputil.HTTPServerRequest) -> None:
        IOLoop.current().spawn_callback(self._stream_response, request)

    async def _stream_response(self, request: httputil.HTTPServerRequest) -> None:
        connection = request.connection
        assert connection is not None

        status_code: int | None = None
        headers_sent = False
        loop = asyncio.get_running_loop()
        stream_queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=2)
        cancelled = threading.Event()
        context = contextvars.copy_context()
        app_future = None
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
            # Keep the application, body iterator, and close() in one copied context. Flask
            # stores its request context in contextvars, so moving iteration to this coroutine
            # would leak a context into the executor thread.
            app_future = IOLoop.current().run_in_executor(
                None, context.run, self._run_app, environ, stream_queue, loop, cancelled)
            event, value = await stream_queue.get()
            if event == "error":
                raise value
            if event != "headers":
                raise RuntimeError(f"WSGI stream started with unexpected event {event}")
            status, response_headers = value
            status_code_str, reason = status.split(" ", 1)
            status_code = int(status_code_str)
            headers = list(response_headers)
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
                await self._stream_queue(connection, stream_queue, declared_length)
            else:
                cancelled.set()
            await app_future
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
            cancelled.set()
            if app_future is not None and not app_future.done():
                try:
                    await asyncio.wait_for(
                        asyncio.shield(app_future),
                        WSGI_WORKER_SHUTDOWN_TIMEOUT_SECONDS,
                    )
                except asyncio.TimeoutError:
                    app_log.warning("Timed out waiting for WSGI worker to stop for %s", request.uri)
                except Exception:
                    pass
            if status_code is not None:
                self._log(status_code, request, environ)

    def _run_app(
        self,
        environ: Dict[Text, Any],
        stream_queue: asyncio.Queue[tuple[str, Any]],
        loop: asyncio.AbstractEventLoop,
        cancelled: threading.Event,
    ) -> None:
        written_chunks: list[bytes] = []
        response_headers_sent = False

        def put_event(event: tuple[str, Any]) -> bool:
            if cancelled.is_set():
                return False
            future = asyncio.run_coroutine_threadsafe(stream_queue.put(event), loop)
            while True:
                try:
                    future.result(timeout=0.1)
                    return True
                except concurrent.futures.TimeoutError:
                    if cancelled.is_set():
                        future.cancel()
                        return False
                except (concurrent.futures.CancelledError, RuntimeError):
                    return False

        def start_response(
            status: str,
            headers: list[tuple[str, str]],
            exc_info: Any | None = None,
        ) -> Callable[[bytes], Any]:
            nonlocal response_headers_sent
            if not response_headers_sent:
                response_headers_sent = True
                if not put_event(("headers", (status, headers))):
                    raise RuntimeError("WSGI response was cancelled")
            return written_chunks.append

        app_response: Any = None
        try:
            app_response = self.wsgi_application(environ, start_response)
            for chunk in app_response:
                while written_chunks:
                    if not put_event(("body", written_chunks.pop(0))):
                        return
                if chunk and not put_event(("body", chunk)):
                    return
            while written_chunks:
                if not put_event(("body", written_chunks.pop(0))):
                    return
            if not response_headers_sent:
                put_event(("error", RuntimeError("WSGI app did not call start_response")))
            else:
                put_event(("end", None))
        except Exception as ex:
            put_event(("error", ex))
        finally:
            if hasattr(app_response, "close"):
                app_response.close()

    async def _stream_queue(
        self,
        connection: Any,
        stream_queue: asyncio.Queue[tuple[str, Any]],
        declared_length: int | None,
    ) -> None:
        sent = 0
        pending = bytearray()
        while True:
            event, value = await stream_queue.get()
            if event == "body":
                pending += value
                if len(pending) >= STREAM_WRITE_BATCH_BYTES:
                    sent += len(pending)
                    if declared_length is not None and sent > declared_length:
                        raise RuntimeError(f"WSGI body exceeds declared Content-Length {declared_length}")
                    await connection.write(bytes(pending))
                    await asyncio.sleep(0)
                    pending.clear()
            elif event == "end":
                sent += len(pending)
                if declared_length is not None and sent != declared_length:
                    raise RuntimeError(f"WSGI body is {sent} bytes, but Content-Length declared {declared_length}")
                if pending:
                    await connection.write(bytes(pending))
                    await asyncio.sleep(0)
                return
            elif event == "error":
                raise value
            else:
                raise RuntimeError(f"Unexpected WSGI stream event {event}")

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
