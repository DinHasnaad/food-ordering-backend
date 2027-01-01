# Notification service (microservice)

SnackTrack's first **microservice**. It owns the bell 🔔 notifications and the order timelines.

```
 Main SnackTrack API (port 8000)              Notification service (port 8001)
 ┌──────────────────────────┐                 ┌──────────────────────────────┐
 │ app/  (the monolith)     │   Kafka topic   │ notifications/               │
 │ orders, payments, menus  │ ──────────────► │ Kafka consumer (own group)   │
 │ publishes order events   │  "food-orders"  │ bell API  /api/notifications │
 └────────────┬─────────────┘                 └──────────────┬───────────────┘
              │                                              │
        PostgreSQL                                   MongoDB database
     (orders, money, menus)                     snacktrack_notifications
```

## What makes it a microservice

| | Main API | Notification service |
|---|---|---|
| Code | `app/` | `notification-service/notifications/` (imports nothing from `app/`) |
| Database | PostgreSQL | its OWN MongoDB database `snacktrack_notifications` |
| API | port 8000 | port 8001 (`/api/notifications`) |
| Runs as | its own program | its own Docker container (own `Dockerfile`, own `requirements.txt`) |
| Talks to the other | publishes events to Kafka | listens to Kafka (consumer group `notification-service`) |

The two services never call each other. The main API doesn't know this service exists;
it only publishes order events. Login tokens (JWT) are made by the main API and only
**checked** here with the same secret key, so no call to the main API is needed.

## API

| Method | Path | What it does |
|---|---|---|
| GET | `/api/notifications` | the bell: unread count + my latest notifications |
| POST | `/api/notifications/read` | mark all mine as read |
| GET | `/api/notifications/order/{order_id}` | one order's notifications (order page) |
| GET | `/health` | is it up, can it reach MongoDB, is the Kafka consumer running |
| GET | `/metrics` | Prometheus metrics |

Swagger: http://localhost:8001/docs

## Run it

1. Copy `.env.example` to `.env` and set `JWT_SECRET_KEY` to the **same** value as the main API's `.env`.
2. From the repo root: `docker compose up -d --build notification-service`
3. Check: http://localhost:8001/health shows `"status": "ok"`.

Without Docker (backend venv active, from inside this folder):
`python -m uvicorn notifications.main:app --port 8001`

## Tests

From the repo root: `python -m pytest notification-service` (17 tests, no Kafka or MongoDB needed).
The main API's tests stay separate: `python -m pytest`.

## When a part fails

| Part down | What happens |
|---|---|
| This service | Orders, payments and the status mover carry on. The bell is empty. When it starts again it catches up from Kafka (nothing lost). |
| MongoDB | The bell shows 0 and an empty list (no error); `/health` answers 503. |
| Kafka | The API still answers; the consumer tries to reconnect every 5 seconds. |
| An event fails 3 times | It goes to the `food-orders-dead-letter` topic with the error. |
