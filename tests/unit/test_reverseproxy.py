from flask import Flask, request

from cps.reverseproxy import ReverseProxied


def script_name_for(environ_script_name):
    app = Flask(__name__)
    proxy = ReverseProxied(lambda environ, start_response: [b""])

    with app.test_request_context("/"):
        request.environ["SCRIPT_NAME"] = environ_script_name
        return proxy.script_name


def test_unproxied_script_name_defaults_to_root():
    assert script_name_for("") == "/"


def test_proxied_script_name_is_preserved():
    assert script_name_for("/calibre/") == "/calibre/"
