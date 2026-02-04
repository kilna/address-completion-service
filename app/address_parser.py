"""Parse Google Address Validation API response into flat address fields."""

import json
import re
from pathlib import Path

_DATA_DIR = Path(__file__).resolve().parent / "data"
_STATE_MAPPINGS_PATH = _DATA_DIR / "state_mappings.json"

_full_to_abbrev: dict[str, str] | None = None


def _load_state_mappings() -> dict[str, str]:
  global _full_to_abbrev
  if _full_to_abbrev is not None:
    return _full_to_abbrev
  if not _STATE_MAPPINGS_PATH.exists():
    _full_to_abbrev = {}
    return _full_to_abbrev
  with open(_STATE_MAPPINGS_PATH, encoding="utf-8") as f:
    data = json.load(f)
  _full_to_abbrev = (data.get("full_to_abbrev_state") or {})
  return _full_to_abbrev


def _sanitize_state(value: str) -> str:
  return re.sub(r"[.,]", "", value.upper().strip())


def normalize_state(value: str | None) -> str | None:
  """Normalize state to 2-letter abbreviation. Returns None if unrecognized."""
  if value is None or not value.strip():
    return None
  mappings = _load_state_mappings()
  if not mappings:
    return value.strip()
  key = _sanitize_state(value)
  abbrev = mappings.get(key)
  if abbrev is not None:
    return abbrev
  valid_abbrevs = set(mappings.values())
  if key in valid_abbrevs:
    return key
  return None


def parse_validated_address(response_body: dict) -> dict:
  """Extract address_1, address_2, city, state, postal_code from validation result.
  State is normalized to 2-letter abbreviation when mappings are available."""
  result = (response_body.get("result") or {}).get("address") or {}
  components = result.get("addressComponents") or []
  out = {
    "address_1": None,
    "address_2": None,
    "city": None,
    "state": None,
    "postal_code": None,
  }
  for c in components:
    ctype = c.get("componentType")
    text = (c.get("componentName") or {}).get("text") or ""
    if ctype == "post_box":
      out["address_1"] = text
    elif ctype == "street_number":
      out["address_1"] = (out["address_1"] or "") + (" " + text if out["address_1"] else text)
    elif ctype == "route":
      out["address_1"] = (out["address_1"] or "") + (" " + text if out["address_1"] else text)
    elif ctype == "subpremise":
      out["address_2"] = text
    elif ctype in ("locality", "sublocality_level_1", "neighborhood"):
      out["city"] = text
    elif ctype == "administrative_area_level_1":
      out["state"] = text
    elif ctype == "postal_code":
      out["postal_code"] = text
  out["state"] = normalize_state(out["state"])
  return out
