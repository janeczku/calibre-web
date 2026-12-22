# -*- coding: utf-8 -*-

#  Flask License
#
#  Copyright © 2010 by the Pallets team, cervinko, janeczku, OzzieIsaacs
#
#  Some rights reserved.
#
#  Redistribution and use in source and binary forms of the software as
#  well as documentation, with or without modification, are permitted
#  provided that the following conditions are met:
#
#  * Redistributions of source code must retain the above copyright notice,
#  this list of conditions and the following disclaimer.
#
#  * Redistributions in binary form must reproduce the above copyright
#    notice, this list of conditions and the following disclaimer in the
#    documentation and/or other materials provided with the distribution.
#
#  * Neither the name of the copyright holder nor the names of its
#    contributors may be used to endorse or promote products derived from
#    this software without specific prior written permission.
#
#  THIS SOFTWARE AND DOCUMENTATION IS PROVIDED BY THE COPYRIGHT HOLDERS AND
#  CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING,
#  BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND
#  FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
#  COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
#  INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT
#  NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF
#  USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
#  ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
#  (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF
#  THIS SOFTWARE AND DOCUMENTATION, EVEN IF ADVISED OF THE POSSIBILITY OF
#  SUCH DAMAGE.
#
# Inspired by http://flask.pocoo.org/snippets/35/

import ipaddress
import os

from . import logger
from .reverse_proxy_auth import is_trusted_proxy_source, to_wsgi_header_key

log = logger.create()


class ReverseProxied(object):
    """Wrap the application in this middleware and configure the
    front-end server to add these headers, to let you quietly bind
    this to a URL other than / and to an HTTP scheme that is
    different from what is used locally.

    Code courtesy of: https://flask.pocoo.org/snippets/35/

    In nginx:
    location /myprefix {
        proxy_pass http://127.0.0.1:8083;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Scheme $scheme;
        proxy_set_header X-Script-Name /myprefix;
        }

    If you cannot configure these headers (for instance, if you are serving calibre-web from
    behind an opaque TLS terminator or unconfigurable reverse proxy), then
    you may also use optional environment variables to achieve the same
    result.

    To configure a prefix override (script name), set PROXY_SCRIPT_NAME
    To configure a scheme override, set PROXY_SCHEME
    To configure a host override, set PROXY_HOST
    To configure a port override, set PROXY_PORT

    When the direct peer address is listed in the "Reverse Proxy Trusted
    IPs/CIDRs" admin setting, REMOTE_ADDR is also replaced with the first
    address in X-Forwarded-For, so per-IP rate limiting (e.g. the Kobo sync
    endpoint) and access logs see the real client instead of the proxy for
    every request.
    """

    def __init__(self, application,
                 script_name=None, scheme=None, forwarded_host=None, port=None):
        self.app = application

        self.env_script = script_name or os.getenv('PROXY_SCRIPT_NAME', '')
        self.env_scheme = scheme or os.getenv('PROXY_SCHEME', '')
        self.env_host = forwarded_host or os.getenv('PROXY_HOST', '')
        self.env_port = str(port or os.getenv('PROXY_PORT', '')).strip()

    @staticmethod
    def _apply_port_to_host(host, port):
        if not host or not port:
            return host
        if host.startswith('['):
            closing = host.find(']')
            if closing != -1:
                # IPv6 literal with optional :port suffix after the closing bracket.
                return host[:closing + 1] + ':' + port
            return host
        if ':' in host:
            return host.rsplit(':', 1)[0] + ':' + port
        return host + ':' + port

    def __call__(self, environ, start_response):
        from . import config

        direct_peer_addr = environ.get("REMOTE_ADDR")
        # Always set our internal snapshot key so downstream trust checks do not
        # depend on whether REMOTE_ADDR happened to exist in this environment.
        environ["CW_INTERNAL_ORIG_REMOTE_ADDR"] = direct_peer_addr or ""

        rp_header_name = config.config_reverse_proxy_login_header_name or ""
        rp_secret_header_name = config.config_reverse_proxy_login_secret_header_name or ""
        header_names = [header for header in (rp_header_name, rp_secret_header_name) if header]
        header_keys = [(header, to_wsgi_header_key(header)) for header in header_names]
        trusted_proxy_config = config.config_reverse_proxy_trusted_ips or ""
        if config.config_allow_reverse_proxy_header_login and any(key in environ for _, key in header_keys):
            if not is_trusted_proxy_source(direct_peer_addr, trusted_proxy_config):
                for header_name, header_key in header_keys:
                    if header_key in environ:
                        environ.pop(header_key, None)
                        log.warning("Discarded reverse proxy auth header '%s' from untrusted source IP-address: %s",
                                    header_name, direct_peer_addr)

        # Only honor X-Forwarded-For when it comes from a trusted proxy (same
        # trust boundary as the reverse proxy auth headers above), otherwise
        # any client could spoof it. Behind an untrusted/unconfigured proxy,
        # REMOTE_ADDR is left as the direct peer address, same as before.
        forwarded_for = environ.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded_for and is_trusted_proxy_source(direct_peer_addr, trusted_proxy_config):
            client_address = forwarded_for.split(",")[0].strip()
            if client_address:
                try:
                    ipaddress.ip_address(client_address)
                except ValueError:
                    log.warning("Ignoring invalid X-Forwarded-For client address: %s", client_address)
                else:
                    environ["REMOTE_ADDR"] = client_address

        script_name = environ.get('HTTP_X_SCRIPT_NAME', self.env_script)
        proxied = False
        if script_name:
            proxied = True
            environ['SCRIPT_NAME'] = script_name
            path_info = environ.get('PATH_INFO', '')
            if path_info and path_info.startswith(script_name):
                environ['PATH_INFO'] = path_info[len(script_name):]

        scheme = (
            environ.get('HTTP_X_SCHEME', '') or
            environ.get('HTTP_X_FORWARDED_PROTO', '')
        ) or self.env_scheme
        if scheme:
            environ['wsgi.url_scheme'] = scheme

        host = environ.get('HTTP_X_FORWARDED_HOST', '') or self.env_host
        host_from_proxy_or_env = bool(host)
        if not host:
            host = environ.get('HTTP_HOST', '')
        host = self._apply_port_to_host(host, self.env_port)
        if host:
            environ['HTTP_HOST'] = host
        if host_from_proxy_or_env or (self.env_port and host):
            proxied = True

        environ["CW_IS_PROXIED"] = proxied

        return self.app(environ, start_response)

    @property
    def is_proxied(self):
        from flask import has_request_context, request
        if not has_request_context():
            return False
        return request.environ.get("CW_IS_PROXIED", False)

    @property
    def script_name(self):
        from flask import has_request_context, request
        if not has_request_context():
            return "/"
        return request.environ.get("SCRIPT_NAME") or "/"
