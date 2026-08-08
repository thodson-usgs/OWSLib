# -*- coding: utf-8 -*-
# =============================================================================
# Copyright (c) 2026 Timothy Hodson
#
# Authors : Timothy Hodson <thodson@usgs.gov>
#
# Contact email: thodson@usgs.gov
# =============================================================================

"""
Tests for how openURL combines the verify argument with Authentication.

``verify`` is tri-state -- True, False, or a path to a CA bundle -- and the
two sources have to be combined without losing a path or re-enabling
verification somebody turned off.

``Authentication.verify`` stats a string path, so the bundles here are real
files.
"""

from unittest import mock

import pytest

from owslib.util import Authentication, openURL


@pytest.fixture(scope='module')
def ca_bundle(tmp_path_factory):
    path = tmp_path_factory.mktemp('certs') / 'custom-ca.pem'
    path.write_text('')
    return str(path)


@pytest.fixture(scope='module')
def auth_bundle(tmp_path_factory):
    path = tmp_path_factory.mktemp('certs') / 'auth-ca.pem'
    path.write_text('')
    return str(path)


def call_verify(**kwargs):
    """Return the verify value openURL would hand to the HTTP layer."""
    with mock.patch('owslib.util.requests.request') as request:
        request.return_value = mock.Mock(status_code=200, headers={})
        openURL('http://example.com/wms', **kwargs)
        return request.call_args[1]['verify']


def test_ca_bundle_survives_a_default_authentication(ca_bundle):
    """The regression: `path and True` evaluates to True, losing the path."""
    auth = Authentication()

    assert auth.verify is True
    assert call_verify(verify=ca_bundle, auth=auth) == ca_bundle


@pytest.mark.parametrize('verify, auth_verify, expected', [
    (True, True, True),
    (True, False, False),
    (False, True, False),
    (False, False, False),
])
def test_boolean_combinations_are_unchanged(verify, auth_verify, expected):
    auth = Authentication(verify=auth_verify)

    assert call_verify(verify=verify, auth=auth) == expected


def test_disabling_still_beats_a_bundle_path(ca_bundle):
    auth = Authentication(verify=False)

    assert call_verify(verify=ca_bundle, auth=auth) is False


def test_bundle_on_the_authentication_is_used(auth_bundle):
    auth = Authentication(verify=auth_bundle)

    assert call_verify(verify=True, auth=auth) == auth_bundle


def test_authentication_keeps_precedence_when_both_carry_a_path(
        ca_bundle, auth_bundle):
    """Unchanged behaviour: the Authentication wins if both name a bundle."""
    auth = Authentication(verify=auth_bundle)

    assert call_verify(verify=ca_bundle, auth=auth) == auth_bundle


def test_verify_without_an_auth_object(ca_bundle):
    """With no Authentication, openURL builds one from the arguments."""
    assert call_verify(verify=ca_bundle) == ca_bundle
    assert call_verify(verify=False) is False
