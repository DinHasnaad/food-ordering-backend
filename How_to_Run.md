# SnackTrack start-up cheatsheet (Windows, PowerShell)

Backend folder: `C:\Users\hasna\ITC-Projects\food-ordering-backend`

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

All 5 should say **running**:

| Container               | What for                            | Open in browser                    |
| ----------------------- | ----------------------------------- | ---------------------------------- |
| snacktrack-kafka        | order events                        | -                                  |
| snacktrack-kafka-ui     | see topics/messages                 | http://localhost:8085              |
| snacktrack-mongodb      | bell notifications + timeline       | Compass: mongodb://localhost:27017 |
| snacktrack-mailpit      | fake email inbox                    | http://localhost:8025              |
| snacktrack-knowledge-db | RAG assistant (pgvector, port 5433) | -                                  |

The main PostgreSQL (port 5432, DB food_ordering) is the Windows install, not Docker. It starts by itself.
If it doesn't: Start menu > **Services** > postgresql-x64-18 > Start.

## 3. Run the tests

```
python -m pytest -q
```

- Expect: all passed, with a few skipped only if PostgreSQL or the knowledge-db is not running.
- Very slow? Docker isn't running (step 1).
- Run one file: `python -m pytest -q tests/test_rate_limits.py`

## 4. Run the app (each in its OWN PowerShell window, venv activated)

| Window               | Command                                                                                              |
| -------------------- | ---------------------------------------------------------------------------------------------------- |
| 1 API                | `python -m uvicorn app.main:app --reload --timeout-graceful-shutdown 3` → http://127.0.0.1:8000/docs |
| 2 status mover       | `python -m consumers.status_mover`                                                                   |
| 3 bell notifications | `python -m consumers.notifications`                                                                  |
| 4 emails             | `python -m consumers.emails`                                                                         |
| 5 frontend           | `cd C:\Users\hasna\ITC-Projects\food-ordering-frontend` then `npm run dev` → http://localhost:5173   |

Only needed for the full order journey: windows 2-4. For sign up/login/menu, window 1 + 5 is enough.

## 5. After pulling new code

```
pip install -r requirements.txt      # if requirements.txt changed
python -m alembic upgrade head       # if a migration was added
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
