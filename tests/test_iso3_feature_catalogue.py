# -*- coding: utf-8 -*-
# =============================================================================
# Copyright (c) 2026 Timothy Hodson
#
# Authors : Timothy Hodson <thodson@usgs.gov>
#
# Contact email: thodson@usgs.gov
# =============================================================================

"""
Tests for ISO 19115-3 feature catalogue parsing.

The FC_* classes referenced self.namespaces without ever setting it, so every
construction raised before parsing anything. These tests parse a catalogue all
the way down to a listed value, which exercises all four classes.
"""

import pytest

from owslib.etree import etree
from owslib.iso3 import (NAMESPACES_V2, FC_FeatureAttribute, FC_FeatureCatalogue,
                         FC_FeatureType, FC_ListedValue)

FEATURE_CATALOGUE = """<?xml version="1.0" encoding="UTF-8"?>
<gfc:FC_FeatureCatalogue
    xmlns:gfc="http://standards.iso.org/iso/19110/gfc/1.1"
    xmlns:cat="http://standards.iso.org/iso/19115/-3/cat/1.0"
    xmlns:gco="http://standards.iso.org/iso/19115/-3/gco/1.0"
    uuid="test-catalogue-1">
  <cat:name><gco:CharacterString>Hydrography</gco:CharacterString></cat:name>
  <cat:versionDate><gco:Date>2026-01-01</gco:Date></cat:versionDate>
  <gfc:featureType>
    <gfc:FC_FeatureType uuid="ft-1">
      <gfc:typeName><gco:LocalName>River</gco:LocalName></gfc:typeName>
      <gfc:definition><gco:CharacterString>A watercourse</gco:CharacterString></gfc:definition>
      <gfc:isAbstract><gco:Boolean>false</gco:Boolean></gfc:isAbstract>
      <gfc:aliases><gco:LocalName>Stream</gco:LocalName></gfc:aliases>
      <gfc:carrierOfCharacteristics>
        <gfc:FC_FeatureAttribute uuid="attr-1">
          <gfc:memberName><gco:ScopedName>discharge</gco:ScopedName></gfc:memberName>
          <gfc:definition><gco:CharacterString>Volumetric flow</gco:CharacterString></gfc:definition>
          <gfc:code><gco:CharacterString>00060</gco:CharacterString></gfc:code>
          <gfc:listedValue>
            <gfc:FC_ListedValue>
              <gfc:label><gco:CharacterString>Approved</gco:CharacterString></gfc:label>
              <gfc:code><gco:CharacterString>A</gco:CharacterString></gfc:code>
            </gfc:FC_ListedValue>
          </gfc:listedValue>
        </gfc:FC_FeatureAttribute>
      </gfc:carrierOfCharacteristics>
    </gfc:FC_FeatureType>
  </gfc:featureType>
</gfc:FC_FeatureCatalogue>
"""


@pytest.fixture
def catalogue():
    element = etree.fromstring(FEATURE_CATALOGUE.encode())
    return FC_FeatureCatalogue(NAMESPACES_V2, element)


def test_catalogue_is_parsed(catalogue):
    assert catalogue.identifier == 'test-catalogue-1'
    assert catalogue.name == 'Hydrography'
    assert catalogue.versiondate == '2026-01-01'
    assert len(catalogue.featuretypes) == 1


def test_feature_type_is_parsed(catalogue):
    feature_type = catalogue.featuretypes[0]

    assert feature_type.identifier == 'ft-1'
    assert feature_type.typename == 'River'
    assert feature_type.definition == 'A watercourse'
    assert feature_type.isabstract is False
    assert feature_type.aliases == ['Stream']


def test_feature_attributes_are_parsed(catalogue):
    """The carrierOfCharacteristics loop is where the undefined name was."""
    attributes = catalogue.featuretypes[0].attributes

    assert len(attributes) == 1
    assert attributes[0].membername == 'discharge'
    assert attributes[0].definition == 'Volumetric flow'
    assert attributes[0].code == '00060'


def test_listed_values_are_parsed(catalogue):
    listed = catalogue.featuretypes[0].attributes[0].listedvalues

    assert len(listed) == 1
    assert listed[0].label == 'Approved'
    assert listed[0].code == 'A'


def test_namespaces_are_threaded_through(catalogue):
    """Every nested object needs its own namespace map to parse."""
    feature_type = catalogue.featuretypes[0]
    attribute = feature_type.attributes[0]

    assert catalogue.namespaces is NAMESPACES_V2
    assert feature_type.namespaces is NAMESPACES_V2
    assert attribute.namespaces is NAMESPACES_V2
    assert attribute.listedvalues[0].namespaces is NAMESPACES_V2


@pytest.mark.parametrize('cls', [FC_FeatureCatalogue, FC_FeatureType,
                                 FC_FeatureAttribute, FC_ListedValue])
def test_empty_construction_still_works(cls):
    """The no-element form is used to build empty records."""
    obj = cls(NAMESPACES_V2)

    assert obj.xml is None
    assert obj.namespaces is NAMESPACES_V2
