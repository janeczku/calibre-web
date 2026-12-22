import time
from unittest.mock import patch

from tornado.simple_httpclient import HTTPStreamClosedError
from tornado.tcpclient import TCPClient
from tornado.testing import AsyncHTTPTestCase, gen_test

from cps.tornado_wsgi import STREAM_WRITE_BATCH_BYTES, MyWSGIContainer


class StreamingWSGITest(AsyncHTTPTestCase):
    body = b"x" * (3 * STREAM_WRITE_BATCH_BYTES + 17)
    declared_length = len(body)
    chunk_size = 8192

    def wsgi_app(self, environ, start_response):
        path = environ["PATH_INFO"]
        if path == "/exact":
            start_response("200 OK", [("Content-Length", str(self.declared_length))])
            return self.chunks(self.body)
        if path == "/unsized":
            start_response("200 OK", [("Content-Type", "application/octet-stream")])
            return self.chunks(self.body)
        if path == "/short":
            start_response("200 OK", [("Content-Length", str(self.declared_length + 100))])
            return self.chunks(self.body)
        if path == "/lazy":
            def lazy_body():
                start_response("200 OK", [("Content-Length", "5")])
                yield b"hello"
            return lazy_body()
        if path == "/slow":
            time.sleep(0.5)
            start_response("200 OK", [("Content-Length", "4")])
            return iter([b"slow"])
        if path == "/fast":
            start_response("200 OK", [("Content-Length", "4")])
            return iter([b"fast"])
        if path == "/write":
            write = start_response("200 OK", [("Content-Length", "8")])
            write(b"HEAD")
            return iter([b"BODY"])
        start_response("200 OK", [("Content-Length", "10")])
        return self.chunks(b"0123456789abcdef")

    def chunks(self, data):
        for offset in range(0, len(data), self.chunk_size):
            yield data[offset:offset + self.chunk_size]

    def get_app(self):
        return MyWSGIContainer(self.wsgi_app)

    def test_body_matching_declared_length_is_streamed_in_full(self):
        response = self.fetch("/exact")

        assert response.code == 200
        assert response.body == self.body

    @gen_test
    async def test_unsized_body_to_http10_client_closes_the_connection_after_body(self):
        stream = await TCPClient().connect("127.0.0.1", self.get_http_port())
        await stream.write(b"GET /unsized HTTP/1.0\r\nConnection: keep-alive\r\n\r\n")
        raw = await stream.read_until_close()

        assert raw.endswith(self.body)

    def test_body_shorter_than_declared_length_aborts_the_connection(self):
        with self.assertRaises(HTTPStreamClosedError):
            self.fetch("/short")

    def test_start_response_called_lazily_from_body_still_responds(self):
        response = self.fetch("/lazy")

        assert response.code == 200
        assert response.body == b"hello"

    def test_write_callable_data_precedes_the_body(self):
        response = self.fetch("/write")

        assert response.body == b"HEADBODY"

    def test_body_longer_than_declared_length_aborts_the_connection(self):
        with self.assertRaises(HTTPStreamClosedError):
            self.fetch("/long")

    @gen_test
    async def test_stream_body_yields_when_writes_complete_immediately(self):
        events = []

        class ImmediateConnection:
            async def write(self, data):
                events.append("write")

        body = [b"x" * STREAM_WRITE_BATCH_BYTES, b"y" * STREAM_WRITE_BATCH_BYTES]
        async def yield_control(delay):
            events.append("yield")

        with patch("cps.tornado_wsgi.asyncio.sleep", side_effect=yield_control):
            await self.get_app()._stream_body(ImmediateConnection(), body, len(b"".join(body)))

        assert events == ["write", "yield", "write", "yield"]

    @gen_test
    async def test_malformed_host_receives_bad_request(self):
        stream = await TCPClient().connect("127.0.0.1", self.get_http_port())
        await stream.write(b"GET / HTTP/1.1\r\nHost: a:\r\nConnection: close\r\n\r\n")
        response = await stream.read_until(b"\r\n\r\n")

        assert response.startswith(b"HTTP/1.1 400 Bad Request")

    @gen_test
    async def test_slow_app_call_does_not_block_other_requests(self):
        slow = self.http_client.fetch(self.get_url("/slow"))
        fast = await self.http_client.fetch(self.get_url("/fast"))
        slow_response = await slow

        assert fast.body == b"fast"
        assert slow_response.body == b"slow"
