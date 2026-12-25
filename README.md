# evolution-engine

FastAPI service (`src/server.py`) that triggers evolution cycles and serves the accumulated knowledge. A scheduler (`src/scheduler.py`) runs the cycles from `src/evolve.py`.

## How to run

`pip install -r requirements.txt`, then `uvicorn server:app --port 3000` from `src/`. The `Dockerfile` starts the scheduler and the API together.

## Environment variables

- `ANTHROPIC_API_KEY`
- `ANYTHINGLLM_TOKEN`
- `ANYTHINGLLM_URL`
- `ENGINE_SECRET`
- `GDRIVE_CREDENTIALS_JSON`
- `GDRIVE_FOLDER_ID`
- `PORT`
- `SUPABASE_SERVICE_ROLE_KEY`
- `SUPABASE_URL`
