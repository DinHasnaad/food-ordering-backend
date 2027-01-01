# SnackTrack start-up cheatsheet (Windows, PowerShell)

Backend folder: `C:\Users\hasna\ITC-Projects\food-ordering-backend`

## Quick start (one command)

```
cd C:\Users\hasna\ITC-Projects\food-ordering-backend
.\scripts\start-snacktrack.ps1
```

It logs in to AWS (SSO) if needed, starts Docker Desktop, runs `docker compose up -d`, opens the 5 program windows from step 4 and opens http://localhost:5173.
`.\scripts\start-snacktrack.ps1 -Quick` starts only the API and the frontend (no consumers: orders won't move, no bell, no emails, no rider route).
Steps 1-4 below are the same thing by hand.

## 1. Start Docker (every morning / after a restart)

1. Open **Docker Desktop** from the Start menu.
2. Wait until the bottom-left says **Engine running** (green).
3. Check from PowerShell: `docker ps` (an empty table is fine, an error means Docker isn't ready yet).

## 2. Start the containers (backend folder)

```
cd C:\Users\hasna\ITC-Projects\food-ordering-backend
.venv\Scripts\Activate.ps1
docker compose up -d
docker compose ps
```

All 11 should say **running**:

| Container                       | What for                                       | Open in browser                    |
| ------------------------------- | ---------------------------------------------- | ---------------------------------- |
| snacktrack-kafka                | order events                                   | -                                  |
| snacktrack-kafka-ui             | see topics/messages                            | http://localhost:8085              |
| snacktrack-mongodb              | bell notifications + sent emails               | Compass: mongodb://localhost:27017 |
| snacktrack-notification-service | the notification MICROSERVICE (the bell)       | http://localhost:8001/docs         |
| snacktrack-redis                | forgot-password codes                          | -                                  |
| snacktrack-mailpit              | fake email inbox                               | http://localhost:8025              |
| snacktrack-knowledge-db         | RAG assistant (pgvector, port 5433)            | -                                  |
| snacktrack-prometheus           | metrics (API, consumers, notification service) | http://localhost:9090              |
| snacktrack-grafana              | dashboard, traces, logs (Sign in admin/admin)  | http://localhost:3000              |
| snacktrack-tempo                | traces (the programs send to port 4318)        | - (open traces in Grafana)         |
| snacktrack-loki                 | logs (port 3100)                               | - (open logs in Grafana)           |

The main PostgreSQL (port 5432, DB food_ordering) is the Windows install, not Docker. It starts by itself.
If it doesn't: Start menu > **Services** > postgresql-x64-18 > Start.

## 3. Run the tests

```
python -m pytest -q
```

- Expect: about 346 passed, with a few skipped only if PostgreSQL or the knowledge-db is not running.
- The notification microservice has its own tests: `python -m pytest notification-service` (17 passed).
- Very slow? Docker isn't running (step 1).
- Run one file: `python -m pytest -q tests/test_rate_limits.py`

## 4. Run the app (each in its OWN PowerShell window, venv activated)

| Window         | Command                                                                                              |
| -------------- | ---------------------------------------------------------------------------------------------------- |
| 1 API          | `python -m uvicorn app.main:app --reload --timeout-graceful-shutdown 3` → http://127.0.0.1:8000/docs |
| 2 status mover | `python -m consumers.status_mover`                                                                   |
| 4 emails       | `python -m consumers.emails`                                                                         |
| 5 frontend     | `cd C:\Users\hasna\ITC-Projects\food-ordering-frontend` then `npm run dev` → http://localhost:5173   |

Only needed for the full order journey: windows 2 and 4 (the bell is the notification service container) (window 2 also plans the rider's route for the map). For sign up/login/menu, window 1 + 5 is enough.
After changing `.env` or pulling new code, close the windows and start them again: each program reads `.env` and the code only when it starts.

## 5. After pulling new code

```
python -m pip install -r requirements.txt   # if requirements.txt changed
python -m alembic upgrade head              # if a migration was added
```

Frontend: `npm install` if package.json changed.
RAG knowledge (only if the policy docs changed or knowledge-db was wiped): `python -m app.assistant.ingest`

## 6. Stop at the end of the day

- Ctrl+C in each window (press twice if uvicorn says "Waiting for connections to close").
- `docker compose stop` (keeps the data). `docker compose down` also keeps data (volumes); **never** use `down -v`, that deletes the Kafka/Mongo/knowledge data.

## Common problems

| Problem                              | Fix                                                                               |
| ------------------------------------ | --------------------------------------------------------------------------------- |
| `uvicorn.exe` blocked by App Control | always use `python -m uvicorn ...` / `python -m pytest`                           |
| Frontend shows old code              | stop `npm run dev`, start it again, then Ctrl+Shift+R                             |
| Port already in use                  | an old window is still running: close it, or `docker compose ps` to see what's up |
| Test payment                         | card 4242 4242 4242 4242, any future date, any CVC                                |
| Rider map shows a straight line      | the status mover window says why: check `ORS_API_KEY` in `.env`, restart window 2 |
| Rider map is grey squares            | check `OS_MAPS_API_KEY` in `.env`, restart window 1                               |
| Grafana "Failed to load dashboard"   | `docker compose restart grafana`, then refresh                                    |
| Consumers say "socket disconnected"  | Kafka stopped: `docker compose up -d`, then restart windows 2-4                   |
