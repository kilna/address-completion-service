import pytest

from app.address_parser import normalize_state, parse_validated_address


def test_parse_validated_address_empty():
  assert parse_validated_address({}) == {
    "address_1": None,
    "address_2": None,
    "city": None,
    "state": None,
    "postal_code": None,
  }


def test_parse_validated_address_nested_empty():
  assert parse_validated_address({"result": {}}) == {
    "address_1": None,
    "address_2": None,
    "city": None,
    "state": None,
    "postal_code": None,
  }


def test_parse_validated_address_street_number_and_route():
  body = {
    "result": {
      "address": {
        "addressComponents": [
          {"componentType": "street_number", "componentName": {"text": "1600"}},
          {"componentType": "route", "componentName": {"text": "Amphitheatre Parkway"}},
        ],
      },
    },
  }
  assert parse_validated_address(body) == {
    "address_1": "1600 Amphitheatre Parkway",
    "address_2": None,
    "city": None,
    "state": None,
    "postal_code": None,
  }


def test_parse_validated_address_full():
  body = {
    "result": {
      "address": {
        "addressComponents": [
          {"componentType": "street_number", "componentName": {"text": "1"}},
          {"componentType": "route", "componentName": {"text": "Main St"}},
          {"componentType": "subpremise", "componentName": {"text": "Apt 2"}},
          {"componentType": "locality", "componentName": {"text": "Springfield"}},
          {"componentType": "administrative_area_level_1", "componentName": {"text": "CA"}},
          {"componentType": "postal_code", "componentName": {"text": "94102"}},
        ],
      },
    },
  }
  assert parse_validated_address(body) == {
    "address_1": "1 Main St",
    "address_2": "Apt 2",
    "city": "Springfield",
    "state": "CA",
    "postal_code": "94102",
  }


def test_parse_validated_address_locality_overwrites():
  body = {
    "result": {
      "address": {
        "addressComponents": [
          {"componentType": "locality", "componentName": {"text": "City1"}},
          {"componentType": "sublocality_level_1", "componentName": {"text": "City2"}},
        ],
      },
    },
  }
  out = parse_validated_address(body)
  assert out["city"] == "City2"


def test_normalize_state_full_to_abbrev():
  assert normalize_state("California") == "CA"
  assert normalize_state("NEW YORK") == "NY"
  assert normalize_state("  district of columbia  ") == "DC"


def test_normalize_state_abbrev_unchanged():
  assert normalize_state("CA") == "CA"
  assert normalize_state("ca") == "CA"


def test_normalize_state_sanitize():
  assert normalize_state("California.") == "CA"
  assert normalize_state("New York,") == "NY"


def test_normalize_state_none_or_empty():
  assert normalize_state(None) is None
  assert normalize_state("") is None
  assert normalize_state("   ") is None


def test_parse_validated_address_state_normalized():
  body = {
    "result": {
      "address": {
        "addressComponents": [
          {"componentType": "administrative_area_level_1", "componentName": {"text": "California"}},
        ],
      },
    },
  }
  out = parse_validated_address(body)
  assert out["state"] == "CA"
