# Mia UI Migration Guide

## Services

- `api` (FastAPI): serves `/sim`, `/metrics`, `/orders`, `/ws/live`.
- `web` (Next.js): primary product UI at port `3000`.
- `mobile` (Expo): local dev app in `mobile/` consuming the same API.
- `bot` and `sim`: strategy/runtime processes.

The legacy Streamlit UI (port 8501) has been removed.

## Bring Up Stack

```bash
docker compose up -d --build api web bot sim
```

## Smoke Verification

1. Run API smoke checks:

```bash
python scripts/smoke_api.py
```

2. Verify web app renders:

- Open `http://localhost:3000`

## Mobile Development

```bash
cd mobile
npm install
npm run start
```

Set environment file:

```bash
EXPO_PUBLIC_API_BASE_URL=http://<your-machine-ip>:8000
```
