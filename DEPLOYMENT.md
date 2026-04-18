# Mia deployment (API brain)

Host the **FastAPI app** on Railway (or any Docker host). The **UI** lives on **Replit** (or elsewhere) and calls Mia over HTTPS.

## Railway

1. Connect this GitHub repo to a new Railway project.
2. Railway should use the root **`Dockerfile`** and **`railway.json`** (Dockerfile builder, healthcheck `/health`).
3. Set variables:
   - **`MIA_API_ONLY`** = `1` (recommended: decision API without local sim/price workers).
   - Optional: **`MIA_EXTERNAL_DECISION_TOKEN`** — if set, send header **`X-Mia-Token`** on `POST /api/external/decision`.
   - Add exchange / Telegram / etc. from `.env.example` only if those code paths are used.
4. **Networking:** generate a public domain. Your **Model / agent endpoint** is:

   `https://<your-railway-host>/api/external/decision`

5. Smoke checks: `GET /health`, `GET /api/external/health`.

## Replit (UI + agent)

Point the Replit agent at the Railway URL above (POST JSON with `symbol`, `price`, optional `indicators`). Do not use `localhost` for Mia when the UI runs on Replit.

## Local Docker (optional)

- **API only:** `docker compose up -d api`
- **API + bot + sim:** `docker compose up -d`

Default API image is **`Dockerfile.api`** (compose). For Railway, the root **`Dockerfile`** + **`requirements.txt`** is used.
