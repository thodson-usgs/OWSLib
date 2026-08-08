# -*- coding: utf-8 -*-
# =============================================================================
# Copyright (c) 2026 Timothy Hodson
#
# Authors : Timothy Hodson <thodson@usgs.gov>
#
# Contact email: thodson@usgs.gov
# =============================================================================

"""
HTTP transport for OWSLib.

All outbound HTTP passes through this module. Centralizing dispatch buys
connection reuse: OWSLib previously called ``requests.get()`` and friends at
module level, and each of those builds a throwaway ``Session``, so every
request paid a fresh TCP connection and TLS handshake. Sessions are pooled per
thread instead, letting urllib3 keep connections alive between calls. Services
that issue several requests in sequence -- OGC API pagination, WMS/WFS
capabilities followed by data requests -- benefit the most.

Keeping dispatch in one place also means a future change of HTTP backend is a
change to this module rather than to every call site.

The request functions mirror the ``requests`` module-level API they replace,
so callers need no changes.
"""

import atexit
import threading

import requests
from requests.cookies import RequestsCookieJar

__all__ = ['close_sessions', 'delete', 'get', 'get_session', 'post', 'put',
           'request']


class _NoStoreCookieJar(RequestsCookieJar):
    """
    A cookie jar that never retains cookies between requests.

    Module-level ``requests`` calls are stateless: the throwaway session each
    one creates is discarded, so a ``Set-Cookie`` never outlives the call. A
    long-lived shared session would instead accumulate cookies and replay them
    on later requests. Pooling should change how bytes reach the server, not
    which bytes are sent, so extraction is suppressed and the previous
    stateless behaviour is preserved.

    Cookies passed per request are unaffected -- ``requests`` merges those into
    a fresh jar for that request -- as is cookie handling within a single
    redirect chain, which is carried on the prepared request rather than here.
    """

    def extract_cookies(self, response, request):
        """Discard cookies set by the server instead of storing them."""
        pass


_local = threading.local()

# Sessions are created per thread but closed globally, so they are tracked
# here too: a thread cannot close another thread's session on its way out.
_sessions = []
_sessions_lock = threading.Lock()


def get_session():
    """
    Return the pooled ``requests.Session`` for the calling thread.

    A session is created on first use and reused afterwards. ``Session`` is not
    documented as thread-safe, so each thread keeps its own; the connection
    pools that make reuse worthwhile live on the session's adapters.

    Note that ``requests`` keys its connection pools on TLS configuration, so a
    single session serves requests with differing ``verify`` and ``cert``
    values without mixing connections between them.

    Exposed so callers can customize transport behaviour -- mounting an adapter
    with retry or proxy settings, for example -- on the session OWSLib uses.
    """
    session = getattr(_local, 'session', None)

    if session is None:
        session = requests.Session()
        session.cookies = _NoStoreCookieJar()
        _local.session = session

        with _sessions_lock:
            _sessions.append(session)

    return session


def close_sessions():
    """
    Close every pooled session and release its connections.

    Registered to run at interpreter exit. Useful directly in tests, and for
    callers wanting to drop idle connections; any later request simply builds a
    new session.
    """
    with _sessions_lock:
        sessions = list(_sessions)
        del _sessions[:]

    for session in sessions:
        session.close()

    _local.__dict__.pop('session', None)


def request(method, url, **kwargs):
    """Send an HTTP request over the calling thread's pooled session."""
    return get_session().request(method, url, **kwargs)


def get(url, params=None, **kwargs):
    """Send a GET request, mirroring ``requests.get``."""
    return request('GET', url, params=params, **kwargs)


def post(url, data=None, json=None, **kwargs):
    """Send a POST request, mirroring ``requests.post``."""
    return request('POST', url, data=data, json=json, **kwargs)


def put(url, data=None, **kwargs):
    """Send a PUT request, mirroring ``requests.put``."""
    return request('PUT', url, data=data, **kwargs)


def delete(url, **kwargs):
    """Send a DELETE request, mirroring ``requests.delete``."""
    return request('DELETE', url, **kwargs)


atexit.register(close_sessions)
