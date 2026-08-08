# -*- coding: utf-8 -*-
# =============================================================================
# Copyright (c) 2026 Timothy Hodson
#
# Authors : Timothy Hodson <thodson@usgs.gov>
#
# Contact email: thodson@usgs.gov
# =============================================================================

"""
Tests for OGC API paging via links[rel=next].

The link-resolution tests run without a socket so they are covered by the
offline CI job. Tests that bind a local HTTP server are marked ``online``,
matching the convention elsewhere in this suite.
"""

import json

import pytest

from owslib.ogcapi import next_page_url
from owslib.ogcapi.features import Features

BASE = 'http://localhost:9999/items?limit=2'


# ------------------------------------------------------- next link resolution

def test_returns_none_without_a_next_link():
    links = [{'rel': 'self', 'href': 'http://localhost:9999/items'}]

    assert next_page_url(links, BASE) is None


def test_returns_none_for_an_empty_link_list():
    assert next_page_url([], BASE) is None


def test_returns_none_when_next_href_is_empty():
    assert next_page_url([{'rel': 'next', 'href': ''}], BASE) is None


def test_follows_an_offset_style_link():
    """The form pygeoapi and ldproxy emit."""
    href = 'http://localhost:9999/items?offset=2&limit=2'

    assert next_page_url([{'rel': 'next', 'href': href}], BASE) == href


def test_follows_an_opaque_cursor_link():
    """The form USGS Water Data emits; must not be parsed or rebuilt."""
    href = 'http://localhost:9999/items?cursor=QUwwMTItOTAxMzUwMDA%3D'

    assert next_page_url([{'rel': 'next', 'href': href}], BASE) == href


def test_resolves_a_relative_link():
    links = [{'rel': 'next', 'href': 'items?offset=2'}]

    assert next_page_url(links, BASE) == 'http://localhost:9999/items?offset=2'


def test_refuses_a_cross_host_link():
    """The href comes from the response body, so it is server-controlled."""
    links = [{'rel': 'next', 'href': 'http://evil.example.com/items?offset=2'}]

    with pytest.raises(RuntimeError, match='cross-host'):
        next_page_url(links, BASE)


def test_strips_userinfo_from_a_next_link():
    """requests would turn user:pass@ into an Authorization header."""
    links = [{
        'rel': 'next',
        'href': 'http://user:pass@localhost:9999/items?offset=2'
    }]

    result = next_page_url(links, BASE)

    assert result == 'http://localhost:9999/items?offset=2'
    assert 'user' not in result
    assert 'pass' not in result


def test_keeps_a_non_default_port_when_stripping_userinfo():
    links = [{'rel': 'next', 'href': 'http://u:p@localhost:9999/items?o=2'}]

    assert next_page_url(links, BASE) == 'http://localhost:9999/items?o=2'


# ------------------------------------------------------------------- paging

def _page(server, features, next_path=None, matched=None):
    """Build a GeoJSON page, optionally advertising a next link."""
    links = [{'rel': 'self', 'href': server.url_for('/collections/l/items')}]

    if next_path is not None:
        links.append({'rel': 'next', 'href': server.url_for(next_path)})

    body = {
        'type': 'FeatureCollection',
        'features': [
            {'type': 'Feature', 'id': f, 'properties': {}, 'geometry': None}
            for f in features
        ],
        'numberReturned': len(features),
        'links': links
    }

    if matched is not None:
        body['numberMatched'] = matched

    return json.dumps(body)


def _serve_landing_page(httpserver):
    """Features() fetches the landing page when constructed."""
    httpserver.expect_request('/').respond_with_data(
        json.dumps({'links': []}), content_type='application/json')


def _serve(httpserver, pages):
    """Wire up /collections/l/items plus /p1.. for the following pages."""
    _serve_landing_page(httpserver)

    for i, (features, next_path) in enumerate(pages):
        path = '/collections/l/items' if i == 0 else f'/p{i}'
        httpserver.expect_request(path).respond_with_data(
            _page(httpserver, features, next_path),
            content_type='application/geo+json')


@pytest.mark.online
def test_pages_are_followed_to_exhaustion(httpserver):
    _serve(httpserver, [
        (['a', 'b'], '/p1'),
        (['c', 'd'], '/p2'),
        (['e'], None),
    ])

    features = Features(httpserver.url_for('/'))
    pages = list(features.collection_items_pages('l'))

    assert len(pages) == 3
    assert [f['id'] for page in pages for f in page['features']] == \
        ['a', 'b', 'c', 'd', 'e']


@pytest.mark.online
def test_paging_stops_on_an_empty_page(httpserver):
    """Some services advertise a next link even when exhausted."""
    _serve(httpserver, [
        (['a'], '/p1'),
        ([], '/p2'),
        (['never'], None),
    ])

    features = Features(httpserver.url_for('/'))
    pages = list(features.collection_items_pages('l'))

    assert len(pages) == 2
    assert pages[1]['features'] == []


@pytest.mark.online
def test_self_referential_link_stops_without_refetching(httpserver):
    """A next link pointing at the page it came from would loop forever."""
    _serve_landing_page(httpserver)
    httpserver.expect_request('/collections/l/items').respond_with_data(
        _page(httpserver, ['a'], '/collections/l/items'),
        content_type='application/geo+json')

    features = Features(httpserver.url_for('/'))
    pages = list(features.collection_items_pages('l'))

    assert len(pages) == 1

    # The first URL is seeded into the seen set, so the cycle is caught
    # before a redundant request rather than after one.
    items_requests = [
        entry for entry in httpserver.log
        if entry[0].path == '/collections/l/items'
    ]
    assert len(items_requests) == 1


@pytest.mark.online
def test_multi_step_cycle_terminates(httpserver):
    """p1 -> p2 -> p1 must stop rather than loop."""
    _serve_landing_page(httpserver)
    httpserver.expect_request('/collections/l/items').respond_with_data(
        _page(httpserver, ['a'], '/p1'),
        content_type='application/geo+json')
    httpserver.expect_request('/p1').respond_with_data(
        _page(httpserver, ['b'], '/p2'),
        content_type='application/geo+json')
    httpserver.expect_request('/p2').respond_with_data(
        _page(httpserver, ['c'], '/p1'),
        content_type='application/geo+json')

    features = Features(httpserver.url_for('/'))
    pages = list(features.collection_items_pages('l'))

    assert [f['id'] for page in pages for f in page['features']] == \
        ['a', 'b', 'c']


@pytest.mark.online
def test_max_pages_limits_the_walk(httpserver):
    _serve(httpserver, [
        (['a'], '/p1'),
        (['b'], '/p2'),
        (['c'], None),
    ])

    features = Features(httpserver.url_for('/'))
    pages = list(features.collection_items_pages('l', max_pages=2))

    assert len(pages) == 2


@pytest.mark.online
def test_max_pages_must_be_positive(httpserver):
    _serve(httpserver, [(['a'], None)])
    features = Features(httpserver.url_for('/'))

    with pytest.raises(ValueError, match='positive'):
        list(features.collection_items_pages('l', max_pages=0))


@pytest.mark.online
def test_collection_items_all_merges_pages(httpserver):
    _serve(httpserver, [
        (['a', 'b'], '/p1'),
        (['c'], None),
    ])

    features = Features(httpserver.url_for('/'))
    result = features.collection_items_all('l')

    assert [f['id'] for f in result['features']] == ['a', 'b', 'c']
    assert result['numberReturned'] == 3
    assert result['type'] == 'FeatureCollection'
    # Paging links describe the first page, not the merged result.
    assert [link['rel'] for link in result['links']] == ['self']


@pytest.mark.online
def test_collection_items_is_unchanged(httpserver):
    """The existing single-page method must keep its behaviour."""
    _serve(httpserver, [
        (['a', 'b'], '/p1'),
        (['c'], None),
    ])

    features = Features(httpserver.url_for('/'))
    result = features.collection_items('l')

    assert [f['id'] for f in result['features']] == ['a', 'b']
    assert any(link['rel'] == 'next' for link in result['links'])


@pytest.mark.online
def test_query_parameters_reach_the_first_page(httpserver):
    """bbox/datetime_/sortby normalisation is shared with collection_items."""
    _serve_landing_page(httpserver)
    httpserver.expect_request(
        '/collections/l/items',
        query_string='bbox=1%2C2%2C3%2C4&datetime=2024&sortby=-name'
    ).respond_with_data(
        _page(httpserver, ['a'], None),
        content_type='application/geo+json')

    features = Features(httpserver.url_for('/'))
    pages = list(features.collection_items_pages(
        'l', bbox=[1, 2, 3, 4], datetime_='2024', sortby=('name', 'desc')))

    assert len(pages) == 1


@pytest.mark.online
def test_a_lone_page_yields_once(httpserver):
    _serve(httpserver, [(['a'], None)])

    features = Features(httpserver.url_for('/'))

    assert len(list(features.collection_items_pages('l'))) == 1
