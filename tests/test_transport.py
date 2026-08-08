# -*- coding: utf-8 -*-
# =============================================================================
# Copyright (c) 2026 Timothy Hodson
#
# Authors : Timothy Hodson <thodson@usgs.gov>
#
# Contact email: thodson@usgs.gov
# =============================================================================

"""
Tests for owslib.transport, the pooled HTTP layer.

Tests that bind a local HTTP server are marked ``online`` to match the
convention elsewhere in this suite: the offline CI job runs with
``--disable-socket``, which blocks loopback sockets too.
"""

import threading

import pytest
import requests

from owslib import transport
from owslib.util import http_get, openURL


@pytest.fixture(autouse=True)
def clean_sessions():
    """Give each test a fresh session, and leave none behind."""
    transport.close_sessions()
    yield
    transport.close_sessions()


# --------------------------------------------------------------- session reuse

def test_session_is_reused_within_a_thread():
    """The whole point: one session, therefore one connection pool."""
    assert transport.get_session() is transport.get_session()


def test_each_thread_gets_its_own_session():
    """``requests.Session`` is not documented as thread-safe."""
    sessions = []
    main_session = transport.get_session()

    def collect():
        sessions.append(transport.get_session())

    threads = [threading.Thread(target=collect) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(sessions) == 3
    assert all(session is not main_session for session in sessions)
    assert len(set(id(session) for session in sessions)) == 3


def test_close_sessions_drops_the_cached_session():
    first = transport.get_session()
    transport.close_sessions()

    assert transport.get_session() is not first


def test_close_sessions_is_idempotent():
    transport.get_session()
    transport.close_sessions()
    transport.close_sessions()


def test_session_does_not_store_cookies():
    """The jar is deliberately inert, keeping dispatch stateless."""
    session = transport.get_session()
    session.cookies.set_cookie(requests.cookies.create_cookie('a', 'b'))

    assert len(session.cookies) == 1

    # What the server sends is what must not be retained.
    assert transport._NoStoreCookieJar().extract_cookies(None, None) is None


def test_differing_tls_settings_do_not_share_a_pool():
    """``verify`` must not leak between requests sharing one session.

    ``requests`` keys its pools on TLS configuration, which is what makes a
    single shared session safe. Asserted here so a future backend change
    cannot quietly drop the guarantee. No connection is opened.
    """
    adapter = transport.get_session().get_adapter('https://example.com')
    prepared = requests.Request('GET', 'https://example.com').prepare()

    verified = adapter.get_connection_with_tls_context(prepared, verify=True)
    unverified = adapter.get_connection_with_tls_context(prepared, verify=False)
    verified_again = adapter.get_connection_with_tls_context(prepared, verify=True)

    assert verified is not unverified
    assert verified is verified_again


# ------------------------------------------------------------ connection reuse

@pytest.mark.online
def test_connections_are_pooled_across_requests(httpserver):
    """A second request to the same origin reuses the first connection."""
    httpserver.expect_request('/pooled').respond_with_data('ok')
    url = httpserver.url_for('/pooled')

    for _ in range(3):
        assert transport.get(url).status_code == 200

    adapter = transport.get_session().get_adapter(url)
    pools = list(adapter.poolmanager.pools._container.values())

    # One origin was contacted, so exactly one pool should exist, and it
    # should have opened a single connection to serve all three requests
    # rather than a fresh one each time.
    assert len(pools) == 1
    assert pools[0].num_connections == 1
    assert pools[0].num_requests == 3


# ----------------------------------------------------------- stateless cookies

@pytest.mark.online
def test_server_cookies_are_not_replayed(httpserver):
    """Pooling must not turn OWSLib into a stateful client."""
    httpserver.expect_request('/set').respond_with_data(
        'ok', headers={'Set-Cookie': 'session=secret; Path=/'})
    httpserver.expect_request('/echo').respond_with_data('ok')

    transport.get(httpserver.url_for('/set'))
    transport.get(httpserver.url_for('/echo'))

    assert len(transport.get_session().cookies) == 0
    assert 'Cookie' not in httpserver.log[1][0].headers


@pytest.mark.online
def test_per_request_cookies_are_still_sent(httpserver):
    """Suppressing storage must not suppress explicitly-passed cookies."""
    httpserver.expect_request('/cookie').respond_with_data('ok')

    transport.get(httpserver.url_for('/cookie'), cookies={'a': 'b'})

    assert httpserver.log[0][0].headers['Cookie'] == 'a=b'


# ------------------------------------------------------------ verb passthrough

@pytest.mark.online
def test_verbs_reach_the_server(httpserver):
    for verb in ('GET', 'POST', 'PUT', 'DELETE'):
        httpserver.expect_request('/verb', method=verb).respond_with_data(verb)

    url = httpserver.url_for('/verb')

    assert transport.get(url).text == 'GET'
    assert transport.post(url, data='x').text == 'POST'
    assert transport.put(url, data='x').text == 'PUT'
    assert transport.delete(url).text == 'DELETE'


@pytest.mark.online
def test_get_passes_params(httpserver):
    httpserver.expect_request(
        '/params', query_string='a=1').respond_with_data('ok')

    assert transport.get(
        httpserver.url_for('/params'), params={'a': 1}).status_code == 200


@pytest.mark.online
def test_post_sends_json(httpserver):
    httpserver.expect_request('/json', json={'a': 1}).respond_with_data('ok')

    assert transport.post(
        httpserver.url_for('/json'), json={'a': 1}).status_code == 200


# ------------------------------------------------- existing helpers still work

@pytest.mark.online
def test_http_get_routes_through_the_pool(httpserver):
    httpserver.expect_request('/helper').respond_with_data('ok')
    url = httpserver.url_for('/helper')

    assert http_get(url).text == 'ok'

    adapter = transport.get_session().get_adapter(url)
    assert len(adapter.poolmanager.pools._container) == 1


@pytest.mark.online
def test_open_url_routes_through_the_pool(httpserver):
    httpserver.expect_request('/openurl').respond_with_data('ok')
    url = httpserver.url_for('/openurl')

    assert openURL(url).read() == b'ok'

    adapter = transport.get_session().get_adapter(url)
    assert len(adapter.poolmanager.pools._container) == 1


@pytest.mark.online
def test_http_get_still_honours_auth(httpserver):
    """``http_prepare`` semantics are unchanged by the transport swap."""
    httpserver.expect_request('/auth').respond_with_data('ok')

    http_get(httpserver.url_for('/auth'), username='user', password='pass')

    assert httpserver.log[0][0].headers['Authorization'].startswith('Basic ')
