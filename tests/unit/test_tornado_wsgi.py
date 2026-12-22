import threading
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from tornado import gen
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
            write = start_response("200 OK", [("Content-Length", "18")])
            def write_body():
                yield b"HEAD"
                write(b"MIDDLE")
                yield b"BODY"
                write(b"TAIL")
            return write_body()
        if path == "/streaming":
            start_response(
                "200 OK",
                [("Content-Type", "text/plain"), ("Content-Length", "11")],
            )
            def streaming_body():
                yield b"first"
                self.stream_continue.wait()
                yield b"second"
            return streaming_body()
        if path == "/blocked":
            start_response("200 OK", [("Content-Length", "5")])
            def blocked_body():
                self.body_started.set()
                self.stream_continue.wait()
                yield b"hello"
            return blocked_body()
        if path == "/iter-thread":
            start_response("200 OK", [("Content-Length", "4")])
            test = self
            class ThreadCheckingBody:
                def __iter__(self):
                    test.iterator_thread = threading.current_thread()
                    return iter([b"iter"])
            return ThreadCheckingBody()
        if path == "/body-thread":
            self.app_thread = threading.current_thread()
            start_response("200 OK", [("Content-Length", "4")])
            test = self

            class ThreadCheckingBody:
                def __iter__(self):
                    return self

                def __next__(self):
                    test.body_thread = threading.current_thread()
                    if getattr(self, "sent", False):
                        raise StopIteration
                    self.sent = True
                    return b"body"

            return ThreadCheckingBody()
        if path == "/multithread":
            body = b"true" if environ["wsgi.multithread"] else b"false"
            start_response("200 OK", [("Content-Length", str(len(body)))])
            return iter([body])
        if path == "/lazy-head":
            def lazy_head_body():
                self.body_started.set()
                start_response("200 OK", [("Content-Length", "5")])
                yield from ()
            return lazy_head_body()
        start_response("200 OK", [("Content-Length", "10")])
        return self.chunks(b"0123456789abcdef")

    def chunks(self, data):
        for offset in range(0, len(data), self.chunk_size):
            yield data[offset:offset + self.chunk_size]

    def get_app(self):
        self.stream_continue = Event()
        self.body_started = Event()
        self.iterator_thread = None
        self.app_thread = None
        self.body_thread = None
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

        headers, body = raw.split(b"\r\n\r\n", 1)
        header_lines = [line.lower() for line in headers.split(b"\r\n")]
        assert body == self.body
        assert b"connection: close" in header_lines
        assert b"connection: keep-alive" not in header_lines

    def test_body_shorter_than_declared_length_aborts_the_connection(self):
        with self.assertRaises(HTTPStreamClosedError):
            self.fetch("/short")

    def test_start_response_called_lazily_from_body_still_responds(self):
        response = self.fetch("/lazy")

        assert response.code == 200
        assert response.body == b"hello"

    def test_write_callable_data_preserves_iteration_order(self):
        response = self.fetch("/write")

        assert response.body == b"HEADMIDDLEBODYTAIL"

    @gen_test
    async def test_headers_are_sent_before_next_body_chunk_is_pulled(self):
        stream = await TCPClient().connect("127.0.0.1", self.get_http_port())
        await stream.write(
            b"GET /streaming HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
        )
        try:
            response = await gen.with_timeout(
                self.io_loop.time() + 1,
                stream.read_until(b"\r\n\r\n"),
            )
        finally:
            self.stream_continue.set()

        assert response.startswith(b"HTTP/1.1 200 OK")
        assert await stream.read_bytes(11) == b"firstsecond"

    @gen_test
    async def test_headers_are_sent_before_first_body_chunk_is_pulled(self):
        stream = await TCPClient().connect("127.0.0.1", self.get_http_port())
        await stream.write(
            b"GET /blocked HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
        )
        try:
            response = await gen.with_timeout(
                self.io_loop.time() + 1,
                stream.read_until(b"\r\n\r\n"),
            )
        finally:
            self.stream_continue.set()

        assert response.startswith(b"HTTP/1.1 200 OK")
        assert await stream.read_bytes(5) == b"hello"

    @gen_test
    async def test_head_does_not_pull_the_response_body(self):
        stream = await TCPClient().connect("127.0.0.1", self.get_http_port())
        await stream.write(
            b"HEAD /blocked HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
        )
        try:
            response = await gen.with_timeout(
                self.io_loop.time() + 1,
                stream.read_until(b"\r\n\r\n"),
            )
            assert not self.body_started.is_set()
        finally:
            self.stream_continue.set()

        assert response.startswith(b"HTTP/1.1 200 OK")

    def test_response_iterable_is_created_in_worker_thread(self):
        response = self.fetch("/iter-thread")

        assert response.body == b"iter"
        assert self.iterator_thread is not threading.main_thread()

    def test_response_body_is_pulled_on_a_separate_executor(self):
        response = self.fetch("/body-thread")

        assert response.code == 200
        assert response.body == b"body"
        assert self.app_thread is not self.body_thread

    def test_environ_reports_multithreaded_worker(self):
        response = self.fetch("/multithread")

        assert response.body == b"true"

    def test_head_does_not_pull_a_lazy_response_body(self):
        response = self.fetch("/lazy-head", method="HEAD", raise_error=False)

        assert response.code == 500
        assert not self.body_started.is_set()

    def test_body_longer_than_declared_length_aborts_the_connection(self):
        with self.assertRaises(HTTPStreamClosedError):
            self.fetch("/long")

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


class CustomExecutorStreamingWSGITest(AsyncHTTPTestCase):
    def get_app(self):
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wsgi-custom")
        self.addCleanup(self.executor.shutdown, wait=True)

        def wsgi_app(environ, start_response):
            body = threading.current_thread().name.encode()
            start_response("200 OK", [("Content-Length", str(len(body)))])
            return iter([body])

        return MyWSGIContainer(wsgi_app, executor=self.executor)

    def test_app_runs_on_configured_executor(self):
        response = self.fetch("/")

        assert response.code == 200
        assert response.body.decode().startswith("wsgi-custom")
