import json
import threading
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from bsport_booker.adapters.http import Response, UrllibTransport


class Studio(BaseHTTPRequestHandler):
    def _reply(self, status: int, body: bytes, *cookie: str) -> None:
        self.send_response(status)
        for value in cookie:
            self.send_header("Set-Cookie", value)
        self.end_headers()
        self.wfile.write(body)

    def _handle(self) -> None:
        if self.path == "/elsewhere":
            self._reply(200, b"{}")
        elif self.path == "/book":
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()
        elif self.path == "/login":
            self._reply(200, b"in", "session=abc")
        elif self.path == "/missing":
            self._reply(404, b"no such class")
        else:
            length = int(self.headers.get("Content-Length", 0))
            echo = {
                "method": self.command,
                "token": self.headers.get("Authorization"),
                "cookie": self.headers.get("Cookie"),
                "body": self.rfile.read(length).decode(),
            }
            self._reply(200, json.dumps(echo).encode())

    do_GET = do_POST = do_PUT = _handle

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def loopback() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Studio)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_a_redirect_comes_back_as_the_3xx_it_is_and_is_never_followed(loopback):
    res = UrllibTransport(timeout=5).request(
        "POST", f"{loopback}/book", headers={"Authorization": "Token t"}, body=b"{}"
    )

    assert res.status == 302


@pytest.mark.parametrize("method", ["GET", "POST", "PUT"])
def test_the_method_headers_and_body_reach_the_server_and_the_answer_comes_back(loopback, method):
    res = UrllibTransport().request(
        method, f"{loopback}/echo", headers={"Authorization": "Token t"}, body=b"hello"
    )

    assert res.status == 200
    echo = json.loads(res.body)
    assert (echo["method"], echo["token"]) == (method, "Token t")
    assert echo["body"] == "hello"


def test_an_error_status_is_an_answer_with_its_body(loopback):
    res = UrllibTransport().request("GET", f"{loopback}/missing", headers={})

    assert res == Response(404, b"no such class")


def test_cookies_set_by_one_answer_come_back_on_the_next_request(loopback):
    transport = UrllibTransport()
    transport.request("GET", f"{loopback}/login", headers={})

    res = transport.request("GET", f"{loopback}/echo", headers={})

    assert json.loads(res.body)["cookie"] == "session=abc"


@pytest.mark.parametrize(("given", "used"), [(None, 30), (5, 5)])
def test_the_timeout_is_given_to_every_request(loopback, monkeypatch, given, used):
    seen = []
    real = urllib.request.OpenerDirector.open

    def spy(self, fullurl, data=None, timeout=None):
        seen.append(timeout)
        return real(self, fullurl, data, timeout)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", spy)
    transport = UrllibTransport() if given is None else UrllibTransport(timeout=given)

    transport.request("GET", f"{loopback}/echo", headers={})

    assert seen == [used]


def test_a_body_that_is_not_utf8_is_read_with_replacement_characters():
    assert Response(200, b"caf\xe9").text() == "caf�"
