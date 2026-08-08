# -*- coding: utf-8 -*-
# =============================================================================
# Copyright (c) 2026 Timothy Hodson
#
# Authors : Timothy Hodson <thodson@usgs.gov>
#
# Contact email: thodson@usgs.gov
# =============================================================================

"""
Tests for extract_time() with indeterminatePosition="now".

That branch used datetime.utcnow(), which is deprecated since Python 3.12
and scheduled for removal. These assert the replacement keeps the same
result and stops emitting the warning.
"""

import warnings
from datetime import datetime, timezone

from owslib.etree import etree
from owslib.util import extract_time

NOW_ELEMENT = '<beginPosition indeterminatePosition="now"></beginPosition>'


def test_now_yields_an_aware_utc_datetime():
    result = extract_time(etree.fromstring(NOW_ELEMENT))

    assert isinstance(result, datetime)
    assert result.tzinfo == timezone.utc
    assert result.isoformat()[-6:] == '+00:00'


def test_now_is_the_current_instant():
    before = datetime.now(timezone.utc)
    result = extract_time(etree.fromstring(NOW_ELEMENT))
    after = datetime.now(timezone.utc)

    assert before <= result <= after


def test_no_deprecation_warning_is_emitted():
    """datetime.utcnow() is deprecated and scheduled for removal."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        extract_time(etree.fromstring(NOW_ELEMENT))

    deprecations = [
        w for w in caught
        if issubclass(w.category, DeprecationWarning) and 'utcnow' in str(w.message)
    ]
    assert deprecations == []
