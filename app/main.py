"""
Address completion service: predictions (autocomplete) and address validation.
Google API key is server-side only. Restrict callers with API_KEYS and optionally ALLOWED_ORIGINS.
"""
import hmac
import os
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.address_parser import parse_validated_address

# Shared HTTP client for outbound requests to Google; reuses connections. Set in lifespan.
_http_client: httpx.AsyncClient | None = None


async def lifespan(app: FastAPI):
  global _http_client
  _http_client = httpx.AsyncClient()
  try:
    yield
  finally:
    await _http_client.aclose()
    _http_client = None


app = FastAPI(
  title="Address Completion Service",
  description="Address autocomplete and validation (provider-agnostic API; currently backed by Google)",
  version="0.1.0",
  lifespan=lifespan,
)

GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
# Places API (New) v1 autocomplete; override with GOOGLE_MAPS_AUTOCOMPLETE_URL if needed.
AUTOCOMPLETE_URL = os.environ.get(
  "GOOGLE_MAPS_AUTOCOMPLETE_URL",
  "https://places.googleapis.com/v1/places:autocomplete",
)
VALIDATE_ADDRESS_URL = os.environ.get(
  "GOOGLE_MAPS_VALIDATE_ADDRESS_URL",
  "https://addressvalidation.googleapis.com/v1:validateAddress",
)

# API key auth: comma-separated list, or single API_KEY. If unset, no auth required.
_api_keys: frozenset[str] | None = None

# Paths that require origin check (client-facing address API).
_API_ADDRESS_PREFIX = "/api/address/"

# Origin allowlist: comma-separated. If set, browser requests (with Origin header) to the address API
# must come from one of these origins; else 403. Requests with no Origin (e.g. server-to-server) are allowed.
_allowed_origins: frozenset[str] | None = None


def _get_allowed_origins() -> frozenset[str]:
  global _allowed_origins
  if _allowed_origins is not None:
    return _allowed_origins
  env = os.environ.get("ALLOWED_ORIGINS") or os.environ.get("ALLOWED_ORIGIN") or ""
  _allowed_origins = frozenset(o.strip().rstrip("/") for o in env.split(",") if o.strip())
  return _allowed_origins


def _is_address_api_path(path: str) -> bool:
  return path.startswith(_API_ADDRESS_PREFIX)


class OriginCheckMiddleware(BaseHTTPMiddleware):
  """Reject browser requests to the address API from origins not in ALLOWED_ORIGINS (if set)."""

  async def dispatch(self, request: Request, call_next):
    if not _is_address_api_path(request.url.path):
      return await call_next(request)
    allowed = _get_allowed_origins()
    if not allowed:
      return await call_next(request)
    raw = request.headers.get("origin") or request.headers.get("referer") or ""
    if raw:
      parsed = urlparse(raw)
      request_origin = f"{parsed.scheme}://{parsed.netloc}".lower() if parsed.scheme and parsed.netloc else raw
      normalized_allowed = {o.rstrip("/").lower() for o in allowed}
      if request_origin not in normalized_allowed and request_origin.rstrip("/") not in normalized_allowed:
        return JSONResponse(
          status_code=status.HTTP_403_FORBIDDEN,
          content={"detail": "Origin not allowed"},
        )
    return await call_next(request)


def _get_api_keys() -> frozenset[str]:
  global _api_keys
  if _api_keys is not None:
    return _api_keys
  keys_env = os.environ.get("API_KEYS") or os.environ.get("API_KEY") or ""
  _api_keys = frozenset(k.strip() for k in keys_env.split(",") if k.strip())
  return _api_keys


_security = HTTPBearer(auto_error=False)


def _constant_time_equals(a: str, b: str) -> bool:
  return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def require_api_key(
  credentials: HTTPAuthorizationCredentials | None = Depends(_security),
) -> None:
  """Dependency: require Bearer token when API_KEYS/API_KEY is set. Otherwise allow unauthenticated."""
  keys = _get_api_keys()
  if not keys:
    return
  if credentials is None or credentials.scheme.lower() != "bearer":
    raise HTTPException(
      status_code=status.HTTP_401_UNAUTHORIZED,
      detail="Missing or invalid Authorization header (expected Bearer token)",
      headers={"WWW-Authenticate": "Bearer"},
    )
  token = (credentials.credentials or "").strip()
  if not token or not any(_constant_time_equals(token, k) for k in keys):
    raise HTTPException(
      status_code=status.HTTP_401_UNAUTHORIZED,
      detail="Invalid API key",
      headers={"WWW-Authenticate": "Bearer"},
    )


app.add_middleware(OriginCheckMiddleware)

# CORS: only whitelisted origins can read responses. Uses same ALLOWED_ORIGINS as Origin check.
# When set, browser JS on other domains cannot read the response; when unset, no cross-origin is allowed.
_cors_origins = list(_get_allowed_origins())
app.add_middleware(
  CORSMiddleware,
  allow_origins=_cors_origins if _cors_origins else [],
  allow_credentials=True,
  allow_methods=["GET", "POST", "OPTIONS"],
  allow_headers=["Authorization", "Content-Type"],
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


@app.get("/")
def index():
  """Serve the stand-alone example form that exercises the API."""
  example = STATIC_DIR / "example.html"
  if example.exists():
    return FileResponse(example)
  return {"message": "Address Completion Service", "docs": "/docs"}


@app.get("/health")
def health():
  return {"status": "ok"}


def _transform_places_v1_suggestions(data: dict) -> dict:
  """Transform Places API (New) v1 autocomplete response to our stable shape (predictions + structured_formatting)."""
  suggestions = data.get("suggestions") or []
  predictions = []
  for s in suggestions:
    place = s.get("placePrediction") or {}
    text_obj = place.get("text") or {}
    desc = text_obj.get("text") or ""
    structured = place.get("structuredFormat") or {}
    main = (structured.get("mainText") or {}).get("text") or ""
    secondary = (structured.get("secondaryText") or {}).get("text") or ""
    if not desc and main:
      desc = f"{main}{' – ' + secondary if secondary else ''}"
    predictions.append({
      "description": desc,
      "structured_formatting": {"main_text": main, "secondary_text": secondary},
      "place_id": place.get("placeId"),
      "place": place.get("place"),
    })
  return {"predictions": predictions}


def _get_http_client() -> httpx.AsyncClient:
  """Use shared client if available (reuses connections to Google); else a one-off client."""
  if _http_client is not None:
    return _http_client
  return httpx.AsyncClient()


async def _predictions_impl(address: str):
  """Provider-agnostic address autocomplete; currently backed by Google Places API (New) v1."""
  if not GOOGLE_MAPS_API_KEY:
    return JSONResponse(
      status_code=500,
      content={"error": "GOOGLE_MAPS_API_KEY not configured"},
    )
  headers = {"X-Goog-Api-Key": GOOGLE_MAPS_API_KEY, "Content-Type": "application/json"}
  body = {"input": address}
  client = _get_http_client()
  own_client = client is not _http_client
  try:
    r = await client.post(AUTOCOMPLETE_URL, json=body, headers=headers)
    r.raise_for_status()
    data = r.json()
    return _transform_places_v1_suggestions(data)
  except httpx.HTTPError as e:
    return JSONResponse(
      status_code=500,
      content={"error": str(e)},
    )
  finally:
    if own_client:
      await client.aclose()


async def _validate_impl(address: str):
  """Provider-agnostic address validation; currently backed by Google."""
  if not GOOGLE_MAPS_API_KEY:
    return JSONResponse(
      status_code=500,
      content={"error": "GOOGLE_MAPS_API_KEY not configured"},
    )
  url = f"{VALIDATE_ADDRESS_URL}?key={GOOGLE_MAPS_API_KEY}"
  body = {
    "address": {
      "languageCode": "en",
      "addressLines": [address],
    },
  }
  client = _get_http_client()
  own_client = client is not _http_client
  try:
    r = await client.post(url, json=body)
    r.raise_for_status()
    data = r.json()
    parsed = parse_validated_address(data)
    parsed["original_address"] = address
    return parsed
  except httpx.HTTPError as e:
    return JSONResponse(
      status_code=500,
      content={"error": str(e)},
    )
  finally:
    if own_client:
      await client.aclose()


@app.get("/api/address/predictions", dependencies=[Depends(require_api_key)])
async def predictions(address: str = Query(..., alias="address")):
  """Return address autocomplete predictions. Query param: address."""
  return await _predictions_impl(address)


@app.get("/api/address/validate", dependencies=[Depends(require_api_key)])
async def validate_address(address: str = Query(..., alias="address")):
  """Validate an address and return parsed components. Query param: address."""
  return await _validate_impl(address)
