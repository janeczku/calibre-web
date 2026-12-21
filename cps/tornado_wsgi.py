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

from tornado.wsgi import WSGIContainer
import tornado

from tornado import httputil
from tornado.ioloop import IOLoop
from tornado.iostream import StreamClosedError
from tornado.log import access_log, app_log

from typing import Callable, Any, Dict, Text

# Small body chunks are coalesced into writes of this size to limit per-chunk overhead
STREAM_WRITE_BATCH_BYTES = 256 * 1024

class MyWSGIContainer(WSGIContainer):

    def __call__(self, request: httputil.HTTPServerRequest) -> None:
        IOLoop.current().spawn_callback(self._stream_response, request)

    async def _stream_response(self, request: httputil.HTTPServerRequest) -> None:
        connection = request.connection
        assert connection is not None
        wsgi_state: dict[str, Any] = {}

        def start_response(
            status: str,
            headers: list[tuple[str, str]],
            exc_info: Any | None = None,
        ) -> Callable[[bytes], Any]:
            wsgi_state["status"] = status
            wsgi_state["headers"] = headers
            return lambda _chunk: None

        app_response: Any = None
        headers_sent = False
        try:
            app_response = self.wsgi_application(MyWSGIContainer.environ(self, request), start_response)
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
            close_after_body = declared_length is None and request.version == "HTTP/1.0"

            start_line = httputil.ResponseStartLine("HTTP/1.1", status_code, reason)
            header_obj = httputil.HTTPHeaders()
            for key, value in headers:
                header_obj.add(key, value)
            await connection.write_headers(start_line, header_obj)
            headers_sent = True

            body_allowed = status_code not in (204, 304) and status_code >= 200 and request.method != "HEAD"
            if body_allowed:
                await self._stream_body(connection, app_response, declared_length)
            connection.finish()
            if close_after_body:
                connection.close()
            self._log(status_code, request)
        except StreamClosedError:
            # The client went away; nothing more can be sent on this connection.
            pass
        except Exception:
            app_log.exception("Error while streaming WSGI response for %s", request.uri)
            if headers_sent:
                # Headers already promised a length or chunked body: close so the client sees a truncated transfer
                connection.close()
            else:
                await connection.write_headers(
                    httputil.ResponseStartLine("HTTP/1.1", 500, "Internal Server Error"),
                    httputil.HTTPHeaders({"Content-Length": "0"}),
                )
                connection.finish()
        finally:
            if hasattr(app_response, "close"):
                app_response.close()

    async def _stream_body(self, connection: Any, app_response: Any, declared_length: int | None) -> None:
        sent = 0
        pending = bytearray()
        for chunk in app_response:
            if not chunk:
                continue
            pending += chunk
            if len(pending) >= STREAM_WRITE_BATCH_BYTES:
                sent += len(pending)
                if declared_length is not None and sent > declared_length:
                    raise RuntimeError(f"WSGI body exceeds declared Content-Length {declared_length}")
                await connection.write(bytes(pending))
                pending.clear()
        sent += len(pending)
        if declared_length is not None and sent != declared_length:
            raise RuntimeError(f"WSGI body is {sent} bytes, but Content-Length declared {declared_length}")
        if pending:
            await connection.write(bytes(pending))


    def environ(self, request: httputil.HTTPServerRequest) -> Dict[Text, Any]:
        try:
            environ = WSGIContainer.environ(self, request)
        except TypeError:
            environ = WSGIContainer.environ(request)
        environ['RAW_URI'] = request.path
        self.env = environ
        return environ

    def _log(self, status_code: int, request: httputil.HTTPServerRequest) -> None:
        if status_code < 400:
            log_method = access_log.info
        elif status_code < 500:
            log_method = access_log.warning
        else:
            log_method = access_log.error
        request_time = 1000.0 * request.request_time()
        assert request.method is not None
        assert request.uri is not None
        ip = self.env.get("HTTP_FORWARD_FOR", None) or request.remote_ip
        summary = (
            request.method  # type: ignore[operator]
            + " "
            + request.uri
            + " ("
            + ip
            + ")"
        )
        log_method("%d %s %.2fms", status_code, summary, request_time)
