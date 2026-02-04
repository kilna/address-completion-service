import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import patch

from app.main import app, _transform_places_v1_suggestions


def test_transform_places_v1_suggestions():
  data = {
    "suggestions": [
      {
        "placePrediction": {
          "text": {"text": "1600 Amphitheatre Parkway, Mountain View, CA, USA"},
          "structuredFormat": {
            "mainText": {"text": "1600 Amphitheatre Parkway"},
            "secondaryText": {"text": "Mountain View, CA, USA"},
          },
          "placeId": "ChIJ2eUgeAK6j4ARbn5u_wAGqWA",
          "place": "places/ChIJ2eUgeAK6j4ARbn5u_wAGqWA",
        },
      },
    ],
  }
  out = _transform_places_v1_suggestions(data)
  assert "predictions" in out
  assert len(out["predictions"]) == 1
  p = out["predictions"][0]
  assert p["description"] == "1600 Amphitheatre Parkway, Mountain View, CA, USA"
  assert p["structured_formatting"]["main_text"] == "1600 Amphitheatre Parkway"
  assert p["structured_formatting"]["secondary_text"] == "Mountain View, CA, USA"
  assert p.get("place_id") == "ChIJ2eUgeAK6j4ARbn5u_wAGqWA"


def test_transform_places_v1_suggestions_empty():
  assert _transform_places_v1_suggestions({}) == {"predictions": []}
  assert _transform_places_v1_suggestions({"suggestions": []}) == {"predictions": []}


@pytest.mark.asyncio
async def test_predictions_401_when_no_bearer():
  with patch("app.main._get_api_keys", return_value=frozenset(["secret-key"])):
    async with AsyncClient(
      transport=ASGITransport(app=app),
      base_url="http://test",
    ) as client:
        r = await client.get("/api/address/predictions", params={"address": "1600"})
  assert r.status_code == 401


@pytest.mark.asyncio
async def test_predictions_401_when_invalid_bearer():
  with patch("app.main._get_api_keys", return_value=frozenset(["secret-key"])):
    async with AsyncClient(
      transport=ASGITransport(app=app),
      base_url="http://test",
    ) as client:
      r = await client.get(
        "/api/address/predictions",
        params={"address": "1600"},
        headers={"Authorization": "Bearer wrong"},
      )
  assert r.status_code == 401


@pytest.mark.asyncio
async def test_predictions_passes_auth_with_valid_bearer():
  with patch("app.main._get_api_keys", return_value=frozenset(["secret-key"])):
    with patch("app.main.GOOGLE_MAPS_API_KEY", ""):
      async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
      ) as client:
        r = await client.get(
          "/api/address/predictions",
          params={"address": "1600"},
          headers={"Authorization": "Bearer secret-key"},
        )
  assert r.status_code == 500
  assert "GOOGLE_MAPS_API_KEY" in (r.json() or {}).get("error", "")


@pytest.mark.asyncio
async def test_predictions_missing_google_key_no_auth_required():
  with patch("app.main.GOOGLE_MAPS_API_KEY", ""):
    async with AsyncClient(
      transport=ASGITransport(app=app),
      base_url="http://test",
    ) as client:
      r = await client.get("/api/address/predictions", params={"address": "1600"})
  assert r.status_code == 500
  assert "GOOGLE_MAPS_API_KEY" in (r.json() or {}).get("error", "")


@pytest.mark.asyncio
async def test_validate_address_missing_api_key():
  with patch("app.main.GOOGLE_MAPS_API_KEY", ""):
    async with AsyncClient(
      transport=ASGITransport(app=app),
      base_url="http://test",
    ) as client:
      r = await client.get("/api/address/validate", params={"address": "1600 Amphitheatre"})
  assert r.status_code == 500
  assert "GOOGLE_MAPS_API_KEY" in (r.json() or {}).get("error", "")


@pytest.mark.asyncio
async def test_predictions_403_when_origin_not_allowed():
  with patch("app.main._get_api_keys", return_value=frozenset()):
    with patch("app.main._get_allowed_origins", return_value=frozenset(["https://trusted.example.com"])):
      async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
      ) as client:
        r = await client.get(
          "/api/address/predictions",
          params={"address": "1600"},
          headers={"Origin": "https://evil.example.com"},
        )
  assert r.status_code == 403
  assert "origin" in (r.json() or {}).get("detail", "").lower()


@pytest.mark.asyncio
async def test_predictions_no_origin_check_when_no_origin_header():
  with patch("app.main._get_api_keys", return_value=frozenset()):
    with patch("app.main._get_allowed_origins", return_value=frozenset(["https://trusted.example.com"])):
      with patch("app.main.GOOGLE_MAPS_API_KEY", ""):
        async with AsyncClient(
          transport=ASGITransport(app=app),
          base_url="http://test",
        ) as client:
          r = await client.get("/api/address/predictions", params={"address": "1600"})
  assert r.status_code == 500
  assert "GOOGLE_MAPS_API_KEY" in (r.json() or {}).get("error", "")


@pytest.mark.asyncio
async def test_index_returns_example_html():
  async with AsyncClient(
    transport=ASGITransport(app=app),
    base_url="http://test",
  ) as client:
    r = await client.get("/")
  assert r.status_code == 200
  ct = r.headers.get("content-type", "")
  assert "text/html" in ct
  assert b"Address completion" in r.content or b"address" in r.content.lower()
