# Continuous Bot Deployment

Vercel is suitable for the Next.js dashboard/API, but not for the Python websocket bot because serverless functions do not keep a long-running process alive.

Use one always-on service for `python-bot`. The included `render.yaml` deploys the FastAPI bot as a Render web service:

- `uvicorn app:app --host 0.0.0.0 --port $PORT`
- `/` serves the bot dashboard
- `/health` is the host health check
- FastAPI lifespan starts `TradingBot`, so the bot runs while the service is live

## Render

1. Push this repository to GitHub/GitLab/Bitbucket.
2. In Render, create a Blueprint from the repo.
3. Fill these secret env vars in the Render dashboard:
   - `BINANCE_TESTNET_KEY`
   - `BINANCE_TESTNET_SECRET`
4. Apply the Blueprint.
5. Open the service URL to check demo orders and bot status.

The Blueprint uses `plan: starter` because free/sleeping services are not appropriate for a continuous trading bot. Use a single instance only; running multiple bot instances on the same Binance account can duplicate orders.

## VPS Alternative

On a VPS, run:

```bash
cd python-bot
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8000
```

For production, run it under `systemd`, Docker, or a process manager so it restarts after crashes or reboot.
