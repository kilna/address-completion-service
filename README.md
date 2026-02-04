# Address Completion Service

A small Python FastAPI service that provides address autocomplete (predictions) and address validation by proxying to Google Maps APIs. Suitable for demos, internal tools, or as a drop-in backend for forms that need address completion.

## API

Client-facing paths are **provider-agnostic** so you can switch backends (e.g. from Google to another provider) without changing callers:

- `GET /health` — Liveness/readiness
- `GET /api/address/predictions?address=<query>` — Address autocomplete (currently backed by Google Places API (New) v1)
- `GET /api/address/validate?address=<address>` — Validate and parse address (currently backed by Google). State is normalized to 2-letter abbreviation (US/territories) when mappings are present.

## Environment

- **GOOGLE_MAPS_API_KEY** (required) — Google Cloud API key with Places API and Address Validation API enabled.
- **GOOGLE_MAPS_AUTOCOMPLETE_URL** (optional) — Override autocomplete endpoint. Default: `https://places.googleapis.com/v1/places:autocomplete` (Places API (New) v1)
- **GOOGLE_MAPS_VALIDATE_ADDRESS_URL** (optional) — Override validation endpoint. Default: `https://addressvalidation.googleapis.com/v1:validateAddress`
- **API_KEYS** or **API_KEY** (optional) — Comma-separated list or single Bearer token. If set, the address API (`/api/address/*`) requires `Authorization: Bearer <token>`. If unset, those endpoints are unauthenticated (suitable for local dev). **Keep this token server-side only** (e.g. on your backend that calls this service); do not send it from browser JS.
- **ALLOWED_ORIGINS** or **ALLOWED_ORIGIN** (optional) — Comma-separated list of origins (e.g. `https://your-portal.example.com`, `http://localhost:3000`). **CORS** is set from this list: only JavaScript on these domains can read the API response (other origins get no `Access-Control-Allow-Origin` so the browser blocks the response). In addition, requests to the address API that send an `Origin` or `Referer` from a non-whitelisted origin are rejected with 403 and the backend provider is not called. Requests with no Origin/Referer (e.g. server-to-server) are always allowed. So only pages on your whitelisted domain(s) can successfully call the API from the browser.

## Protecting your Google spend

To avoid unauthorized use (and Google API cost):

1. **Google API key stays server-side** — It is only used inside this service; clients never see it.
2. **Bearer token (API_KEYS/API_KEY) server-side only** — Give the token only to your own backend(s). Your frontend calls your backend; your backend calls this service with the Bearer token. The frontend never calls this service directly with a secret.
3. **ALLOWED_ORIGINS** — When set, only JavaScript running on those domains can successfully call the API from the browser: **CORS** limits who can read the response, and the server rejects (403) requests from other origins so Google is never called. So a random site cannot embed a form that uses the user’s browser to hit your API and burn quota. Set this to your frontend origin(s), e.g. `https://your-portal.example.com`.

## Development (all in container)

No local Python or venv. Build once, then run tests and the app from the image (with volume mounts so code changes are picked up without rebuilding).

```bash
make build     # build image (required once)
make test      # run pytest in container (mounts app/ and tests/)
make lint      # run ruff in container
make run       # run service on port 8000 (set GOOGLE_MAPS_API_KEY)
```

- API docs: http://localhost:8000/docs  
- Example form: http://localhost:8000/

## Example form

Open http://localhost:8000/ in a browser for a stand-alone demo form that uses the predictions and validate_address endpoints. No framework required; it runs against the same server.

## Build & release (Make)

Image name, description, and platforms come from `PROJECT.yml`. Versioned releases are driven by `CHANGELOG.yml` (see repo root comment in `Makefile`).

```bash
make info        # show IMAGE, VERSION, PLATFORMS, etc.
make build       # build image for current OS/arch (tag: $(IMAGE):build)
make build-all   # build multi-platform and push $(IMAGE):build
make test        # run pytest in container
make run         # run container (GOOGLE_MAPS_API_KEY required)
make lint        # run ruff in container
```

**Release** (clean tree, version in CHANGELOG.yml, branch matches):

```bash
make release VERSION=0.1.0   # GitHub release + Docker tags (VER, edge/latest/minor/major as applicable)
make unrelease VERSION=0.1.0 # delete GitHub release and Docker tags
```

Requires `yq`, and for release/unrelease: `gh`, and optionally `hub-tool` + `docker-pushrm` for Docker tag cleanup and registry description.

## Helm

Chart is under `helm/address-completion-service/`.

1. Create a Kubernetes Secret with key `GOOGLE_MAPS_API_KEY`, or use your preferred secret manager (e.g. Sealed Secrets, external-secrets).
2. Install with an existing secret:

   ```bash
   helm install address-completion ./helm/address-completion-service \
     --set image.registry=your-registry \
     --set image.repository=address-completion-service \
     --set existingSecret=your-google-maps-secret
   ```

3. For local/dev only, create the secret from values (not for production):

   ```bash
   helm install address-completion ./helm/address-completion-service \
     --set createSecret=true \
     --set env.GOOGLE_MAPS_API_KEY=your-key
   ```

## License

MIT
