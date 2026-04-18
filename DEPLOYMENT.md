# Mia Deployment Guide

## Backend (Railway)

1. Connect the repository to Railway.
2. Set start command:
   - `uvicorn backend.main:app --host 0.0.0.0 --port 8000`
3. Add environment variables:
   - `JWT_SECRET`
   - `MIA_DEMO_EMAIL`
   - `MIA_DEMO_PASSWORD`
   - exchange/news/alert vars from `.env` as needed
4. Deploy and copy public backend URL.

## Frontend (Vercel)

1. Connect repository and set root to `web/`.
2. Add environment variables:
   - `NEXT_PUBLIC_API_BASE_URL=https://<your-backend>.up.railway.app`
   - `NEXT_PUBLIC_WS_BASE_URL=wss://<your-backend>.up.railway.app`
3. Deploy.

## Mobile (Expo)

Set:
- `EXPO_PUBLIC_API_BASE_URL=https://<your-backend>.up.railway.app`

Use `wss://` websocket endpoint in production.
