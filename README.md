# SnackTrack

_Every restaurant, every cuisine, tracked to your door._

SnackTrack is a food ordering website for quick food and snacks. Customers find restaurants near them, order from one restaurant at a time, pay by card (test mode) and follow the order live until it arrives, with a countdown and a rider moving on a street map. Restaurant owners manage their own restaurants and menus, and an admin approves them and sets the platform fees.

This repo is the **backend** (FastAPI + PostgreSQL + Kafka). The frontend lives in [food-ordering-frontend](https://github.com/DinHasnaad/food-ordering-frontend) (React + TypeScript + Vite).

## Main features

**Customers**

- Find restaurants by browser location, postcode or full address (OS Places: type a postcode, pick the house from the list), nearest and quickest first
- Search restaurants and dishes ("tikka", "vegan wrap") with PostgreSQL full-text search, plus a "Ready fast near you" row
- Browse menus without an account; sign up or log in (email or Google) only when ordering
- Dish sizes, diet labels (Vegetarian, Vegan, Non-veg), Halal labels, the 14 UK allergens on every dish and a "Free from" filter
- Cart (one restaurant at a time), checkout with a clear price breakup and an "Arrives at about" time before paying
- Card payment with **Stripe in test mode** (no real money)
- **Live order tracking**: the status moves Paid, Preparing, Out for delivery, Delivered by itself (Kafka), and the page updates without refreshing (Server-Sent Events)
- **Live countdown** worked out from each dish's prep time (set by the restaurant), rider pickup, ride distance and a 2-minute buffer
- **Live rider map**: a real street map (Ordnance Survey) with the rider moving along the shortest cycling route (OpenRouteService), in step with the countdown
- Bell notifications (MongoDB) and order emails ("Order confirmed", "Delivered")
- Cancel within 2 minutes of paying (or when very late) with an automatic Stripe test refund
- Ratings: 1 to 5 stars, tags and a comment after delivery
- **Ask SnackTrack**: an AI assistant (RAG + LangGraph agent) that answers questions about dishes, allergens, delivery and the customer's own order
- Forgot password with a 6-digit email code (Redis, 10 minutes)

**Restaurant owners** ("Become a partner")

- Add and edit restaurants (address, opening hours, delivery radius) and one photo (Amazon S3)
- Add dishes with price, sizes, prep time, allergens, labels and an emoji; mark sold out
- Every new or changed restaurant or dish waits for the admin's approval

**Admin**

- Approve or reject restaurants and dishes (with a reason)
- Set the service fee %, delivery fee and an optional surcharge (e.g. "Rain surcharge")
- **System health** page: which part of the system is down, what customers notice and what to do

**Engineering**

- Layers: route, service (numbered business rules), repository (database)
- **Monolith + one microservice**: the main API (`app/`) plus the **notification microservice** (`notification-service/`) with its own database, API and container (see Architecture below)
- Event-driven with Kafka: status mover, emails and the notification service each read every order event, 3 tries then a dead-letter topic
- Design for failure: circuit breakers, friendly 503s, consumers catch up after a restart (see the table below)
- Security: JWT access + refresh tokens, roles, CSRF tokens, rate limits, security headers, CORS
- Observability: metrics (Prometheus), traces (OpenTelemetry + Tempo) and logs (Loki), all in Grafana
- AI quality: LangSmith tracing and a Ragas evaluation with a 0.70 pass mark
- About 360 pytest tests (346 main API + 17 notification service)

## Architecture: a modular monolith plus one microservice

SnackTrack is mostly a **modular monolith**: one main API (`app/`) split into clear layers and folders, with one PostgreSQL database for users, menus, orders and money. The bell notifications are a separate **microservice** (`notification-service/`). The two never call each other: they only talk through **Kafka events**.

```
 React frontend (5173)
    │  most pages                          │  the bell 🔔
    ▼                                      ▼
 Main API  app/  (port 8000)          Notification service  notification-service/  (port 8001)
 monolith: orders, payments,          microservice: own FastAPI app, own Dockerfile,
 menus, owner, admin, assistant       own requirements.txt, checks the same JWT
    │                                      ▲
    │ publishes order_paid,                │ reads every order event
    │ order_preparing ...                  │ (own consumer group)
    └──────────►  Kafka topic "food-orders" ─┘
    │                                      │
 PostgreSQL (orders, money)           MongoDB database snacktrack_notifications
                                      (only this service uses it)
```

|             | Main API (monolith)          | Notification service (microservice)                                 |
| ----------- | ---------------------------- | ------------------------------------------------------------------- |
| Code        | `app/`                       | `notification-service/notifications/` (imports nothing from `app/`) |
| Database    | PostgreSQL                   | its own MongoDB database                                            |
| API         | port 8000                    | port 8001, `/api/notifications`                                     |
| Runs as     | Python program on the laptop | Docker container (`docker compose`)                                 |
| If it stops | the shop stops               | only the bell stops; it catches up from Kafka when it starts again  |

**Why not split everything?** Orders, payments, menus and the owner pages share the same tables and need one database transaction at checkout. Splitting them would mean a database per service and distributed transactions (sagas) for a one-person project. The bell was the right first microservice: it owns its own data and only needs events. The next candidate would be emails, the same way.

## Customer journey (happy path)

1. Anyone can open the website and browse; no account is needed to look around.
2. The navbar asks where to deliver: the customer types a postcode and picks their address, or lets the browser use their location.
3. Restaurants that deliver there are listed, nearest and quickest first, with cuisine chips and a search box.
4. The customer opens a restaurant, sees the menu with sizes, labels and allergens, and presses Add to cart.
5. If they are not logged in, they sign up or log in (email or Google) and come straight back with the dish in the cart.
6. At checkout the address and phone are filled in, and they see the price breakup and the arrival time.
7. They pay with a Stripe test card and land on the order page with a green "Order confirmed" banner.
8. The order page shows the countdown ring, the 4 steps ticking by themselves, the bell message and the **Track your rider** map.
9. They get a "Delivered" email and rate the restaurant.

## Known limitations

- **Test payments only.** Stripe runs in test mode, so no real card is charged. Cash on delivery is deliberately not offered, because it is open to fake orders.
- **The restaurant and the rider are simulated.** The status mover (a Kafka consumer) moves each order along at the times worked out at payment, and the rider on the map moves by the clock between pickup and delivery time. A real rider app would send GPS points instead.
- **Estimated times.** The countdown comes from prep time, pickup and distance, not live traffic. A demo speed setting (admin) runs the clock faster so a whole order fits in a few minutes.
- **Full addresses need OS Places.** It runs on an OS Data Hub trial key; without a key the site falls back to postcodes only (postcodes.io).
- **Map limits.** The map only uses the free OS OpenData zoom levels (7 to 16), and OpenRouteService's free plan has a daily limit. If the route service is down, the map draws a straight line.
- **Location needs a secure address.** Browsers only share location on https or localhost.
- **Sample data.** Restaurants and dishes come from data migrations until real owners add their own. Dishes use emojis, not photos, to keep the SnackTrack look.
- **Runs on a laptop for now.** The Kubernetes (EKS) deployment is still being built (see Where it runs).

## Tech stack

| Area              | Tools                                                                                   |
| ----------------- | --------------------------------------------------------------------------------------- |
| API               | Python, FastAPI, Pydantic                                                               |
| Databases         | PostgreSQL (SQLAlchemy, Alembic, full-text search), MongoDB, Redis, pgvector            |
| Security          | OAuth2 + JWT, refresh tokens, Google login, CSRF, rate limiting, security headers, CORS |
| Events and live   | Kafka (retry + dead-letter topic), Server-Sent Events                                   |
| Outside services  | Stripe (test mode), OS Places, OS Maps API, OpenRouteService, postcodes.io, Amazon S3   |
| AI assistant      | OpenAI, LangChain, LangGraph, LangSmith, Ragas                                          |
| Observability     | Prometheus, Grafana, OpenTelemetry, Tempo, Loki                                         |
| Emails            | SMTP, Mailpit (fake inbox for development)                                              |
| Testing           | pytest                                                                                  |
| Running and cloud | Docker Compose; AWS (S3, EKS) with Terraform and GitHub Actions in `snacktrack-infra`   |

## Epics

| Epic                          | What it covers                                                                             |
| ----------------------------- | ------------------------------------------------------------------------------------------ |
| 1. Sign up, login and profile | accounts, login, Google, roles, forgot password                                            |
| 2. Restaurants and menus      | location and addresses, restaurants, menus, sizes, labels, allergens, search, ratings      |
| 3. Checkout                   | cart, orders, price breakup, payment, cancel and refund, live status, countdown, rider map |
| 4. Restaurant owner and admin | owner tools (restaurants, dishes, photos), approvals, platform fees                        |
| 5. AWS deployment             | safe AWS setup (SSO, OIDC), Terraform, Kubernetes on EKS                                   |

## Sprints

| Sprint | Goal                                           | Dates                     |
| ------ | ---------------------------------------------- | ------------------------- |
| 1      | Customer can sign up and browse                | 9 to 16 Dec 2026          |
| 2      | Customer can order and pay                     | 17 to 24 Dec 2026         |
| 3      | Owner, admin, AI assistant, observability, AWS | 25 Dec 2026 to 5 Jan 2027 |

Every story is a GitHub issue with acceptance criteria, an epic label and a sprint milestone. See the [issues](https://github.com/DinHasnaad/food-ordering-backend/issues) and [milestones](https://github.com/DinHasnaad/food-ordering-backend/milestones).

## Run it on your laptop (Windows, PowerShell)

You need Python, PostgreSQL (database `food_ordering`), Docker Desktop and Node.js (for the frontend). For the full step-by-step guide see [How_to_Run.md](How_to_Run.md).

1. Make a virtual environment and install the packages:

   ```
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env` and fill in your own values. `.env` holds secrets, so it is never committed.

   | Setting                                                   | What it is                                          |
   | --------------------------------------------------------- | --------------------------------------------------- |
   | `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_NAME` | The PostgreSQL login and database                   |
   | `JWT_SECRET_KEY`                                          | A long random secret used to sign login tokens      |
   | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`                | From Google Cloud, for "Continue with Google"       |
   | `STRIPE_SECRET_KEY`                                       | Stripe **test** secret key (starts `sk_test_`)      |
   | `OS_PLACES_API_KEY`, `OS_MAPS_API_KEY`                    | OS Data Hub key (addresses and map pictures)        |
   | `ORS_API_KEY`                                             | OpenRouteService key (the rider's route)            |
   | `OPENAI_API_KEY`, `LANGSMITH_*`                           | The AI assistant and its tracing                    |
   | `ADMIN_EMAIL`, `ADMIN_PASSWORD`                           | The one admin account, made by a data migration     |
   | `AWS_REGION`, `AWS_PROFILE`, `S3_PHOTOS_BUCKET`           | Restaurant photos in S3 (empty bucket = photos off) |
   | `OTEL_EXPORTER_OTLP_ENDPOINT`, `LOKI_URL`                 | Traces and logs (empty = off)                       |

3. Start the containers (Kafka, Kafka UI, MongoDB, Redis, Mailpit, knowledge database, Prometheus, Grafana, Tempo, Loki):

   ```
   docker compose up -d
   ```

4. Build the tables and sample data, and load the assistant's knowledge:

   ```
   python -m alembic upgrade head
   python -m app.assistant.ingest
   ```

5. Copy `notification-service/.env.example` to `notification-service/.env` and set the same `JWT_SECRET_KEY` as the main `.env`.

6. Start everything with one command (the Docker containers including the notification service, then the API, 2 consumers and the frontend, each in its own window). `-Quick` starts only the API and the frontend:

   ```
   .\scripts\start-snacktrack.ps1
   ```

   Or by hand: `python -m uvicorn app.main:app --reload --timeout-graceful-shutdown 3`, `python -m consumers.status_mover`, `python -m consumers.emails`, and `docker compose up -d --build notification-service` for the bell.

7. Run the tests: `python -m pytest` (main API) and `python -m pytest notification-service` (the microservice). The assistant's quality check: `python -m evaluation.run_ragas` (needs `requirements-eval.txt`, about 5 minutes).

**Test payments:** card `4242 4242 4242 4242` always succeeds and `4000 0000 0000 0002` is always declined. Use any future expiry date and any 3-digit security code.

| Address                    | What                           |
| -------------------------- | ------------------------------ |
| http://localhost:5173      | SnackTrack (frontend)          |
| http://127.0.0.1:8000/docs | API docs (Swagger)             |
| http://127.0.0.1:8001/docs | Notification service docs      |
| http://localhost:8085      | Kafka UI (topics and messages) |
| http://localhost:8025      | Mailpit (the order emails)     |
| http://localhost:3000      | Grafana (admin / admin)        |

## How the code is organised

Route (takes the request) → Service (business rules, numbered "Rule 1", "Rule 2" ...) → Repository (talks to the database). Outside services (Stripe, OS, OpenRouteService, postcodes.io, S3) each have their own client file behind a circuit breaker.

| Folder                  | What is in it                                                               |
| ----------------------- | --------------------------------------------------------------------------- |
| `app/routers/`          | Customer routes (auth, restaurants, cart, orders, map, live stream, health) |
| `app/services/`         | Business rules (checkout, cancel, status, route, emails, search ...)        |
| `app/repositories/`     | Database queries (PostgreSQL and MongoDB)                                   |
| `app/restaurant/`       | Restaurant owner routes, rules and schemas                                  |
| `app/admin/`            | Admin approvals, fee settings and System health                             |
| `app/assistant/`        | Ask SnackTrack: knowledge store, tools, LangGraph agent                     |
| `consumers/`            | Kafka consumers: status mover, emails                                       |
| `notification-service/` | The notification MICROSERVICE (own app, tests, Dockerfile, README)          |
| `alembic/`              | Database migrations (tables and sample data)                                |
| `knowledge/`            | The assistant's policy documents                                            |
| `evaluation/`           | Ragas questions and the evaluation script                                   |
| `observability/`        | Prometheus, Grafana, Tempo and Loki set-up files                            |
| `tests/`                | pytest tests (fakes for outside services)                                   |

### One order, start to finish

1. **Checkout** (`checkout_service.py`): the order, its dishes and the Stripe payment are saved in one transaction, and the countdown times are worked out.
2. **Payment confirmed** (`routers/orders.py`): Stripe says yes, the cart is emptied and an `order_paid` event goes to Kafka (topic `food-orders`).
3. **Status mover** (`consumers/status_mover.py`): plans the rider's route (`route_service.py`), then moves the order to Preparing, Out for delivery and Delivered at the saved times, sending an event each time.
4. **Notifications and emails**: the notification microservice (`notification-service/notifications/consumer.py`) writes the bell message to its own MongoDB database, and `consumers/emails.py` sends the emails.
5. **Live page** (`live_updates.py`, `routers/live.py`): every event is pushed to the open order page, which reloads straight away.

## Where it runs

- **Now:** on the developer's laptop. PostgreSQL is installed on Windows; everything else runs in Docker Compose. Restaurant photos are in a real, private S3 bucket (London region).
- **Next (Sprint 3):** Kubernetes on Amazon EKS in the London region. The cluster is created with Terraform from a separate repo (`snacktrack-infra`) by a GitHub Actions pipeline that logs in to AWS with OIDC (no stored keys). The cluster is destroyed after each use to keep costs down.

## What happens when a part fails

SnackTrack is built so that one part failing does not take the whole shop down (design for failure). The admin's **System health** page (`/admin/health`) shows which part is down, what customers notice and what to do.

| Part that fails                         | What customers notice                                | How the app copes                                                                                                                  | What to do                                                                   |
| --------------------------------------- | ---------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| PostgreSQL (main database)              | Can't log in, browse or pay                          | Friendly 503 "please try again in a minute"; reconnects by itself when it is back (`pool_pre_ping`)                                | Start PostgreSQL. On AWS: RDS Multi-AZ fails over to a standby automatically |
| Kafka                                   | Live ticks, bell and emails are late                 | Orders save and payments still succeed; events are sent when Kafka is back                                                         | `docker compose up -d kafka`                                                 |
| A Kafka consumer (status mover, emails) | Its part stops (orders don't move, no emails)        | The API keeps working; the consumer catches up on missed events when it starts                                                     | Start the consumer again                                                     |
| Notification service (microservice)     | The bell is empty                                    | Everything else works (it is a separate service); it catches up from Kafka when it starts                                          | `docker compose up -d notification-service`                                  |
| One bad event                           | Nothing (other orders carry on)                      | Retried 3 times, then kept on the dead-letter topic                                                                                | Kafka UI, topic `food-orders-dead-letter`: read the error, fix, send again   |
| MongoDB                                 | No new bell messages                                 | Pages still load; the bell shows nothing new                                                                                       | `docker compose up -d mongodb`                                               |
| Redis                                   | Forgot password doesn't work                         | Clear 503 message; everything else works                                                                                           | `docker compose up -d redis`                                                 |
| Stripe                                  | Can't pay right now                                  | 503 "try again"; nothing saved or charged. A payment taken but not saved is checked with Stripe again, so nothing is charged twice | Check the Stripe status page / dashboard                                     |
| postcodes.io / OS Places                | Less exact addresses                                 | Circuit breaker stops calling it; falls back to the postcode area                                                                  | Nothing; it recovers by itself                                               |
| OpenRouteService (rider route)          | The map shows a straight line instead of the streets | Circuit breaker; route source saved as "straight", the rider still moves with the countdown                                        | Check `ORS_API_KEY`; new orders get the street route again                   |
| OS Maps API (map pictures)              | Grey squares on the rider map                        | Only the map tiles answer 503; the countdown, steps and rider still work                                                           | Check `OS_MAPS_API_KEY`                                                      |
| OpenAI / knowledge database             | The assistant is unavailable                         | Only the assistant answers 503                                                                                                     | Check the OpenAI key / `docker compose up -d knowledge-db`                   |
| Prometheus, Grafana, Tempo or Loki      | Nothing                                              | The app carries on; metrics, traces and logs are sent in the background and are simply missing for that time                       | `docker compose up -d`                                                       |

## Observability (see what the app is doing)

When something goes wrong, three kinds of data answer three questions. Grafana shows all three on one screen.

| Kind                                     | Tool                  | Question it answers               | Example                                                                        |
| ---------------------------------------- | --------------------- | --------------------------------- | ------------------------------------------------------------------------------ |
| Metrics (numbers over time)              | Prometheus            | Is something wrong, and how much? | Error rate, response time, orders paid, dead-letter count                      |
| Traces (one piece of work, step by step) | Tempo + OpenTelemetry | Where did it go wrong?            | One payment: API → SQL queries → Kafka → status mover → notifications → emails |
| Logs (what the code wrote)               | Loki                  | Why did it go wrong?              | "attempt 1 of 3 failed for ST-10027: Could not send email"                     |

Everything runs in Docker (`docker compose up -d`) and is set up from files in `observability/` (provisioning), so the dashboard, data sources and alerts appear with no clicking.

| What                     | Address                            | Notes                                                                                                |
| ------------------------ | ---------------------------------- | ---------------------------------------------------------------------------------------------------- |
| Grafana                  | http://localhost:3000              | Opens on the "SnackTrack API" dashboard. Click **Sign in** (admin / admin) to use Explore            |
| Prometheus               | http://localhost:9090              | **Status > Targets** shows the 4 programs it reads (API, status mover, emails, notification service) |
| API health               | http://localhost:8000/health       | PostgreSQL, Kafka, MongoDB, Redis: `ok` or `degraded` (503 if PostgreSQL is down)                    |
| API metrics              | http://localhost:8000/metrics      | Raw numbers that Prometheus reads every 15 seconds                                                   |
| Admin System health page | http://localhost:5173/admin/health | The same health in plain English, with what to do (admin login)                                      |

Switch traces and logs on in `.env` (empty = off, which is what the tests use):

```
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
LOKI_URL=http://localhost:3100
```

### Follow one order (trace and logs)

1. Pay for an order in SnackTrack.
2. Grafana > **Explore** > pick **Tempo** > **TraceQL**, type `{ name =~ ".*confirm-payment" }`, press Shift+Enter.
3. Click the newest **Trace ID**. The waterfall shows the API request, every SQL query, the Kafka publish, the status mover, emails and the notification service, all in one trace (two services, one trace). The trace ID travels in the Kafka message header `traceparent`.
4. Click any row, then **Related logs**: the log lines of all 4 programs for this order (same trace ID).
5. From a log line in Loki, **Open trace in Tempo** goes back to the trace.

Placing the order (`POST /api/orders`) and the timed moves (out for delivery, delivered) are their own traces, because they are separate pieces of work. To find them: `{ span.order.number = "ST-10027" }`.

### The "SnackTrack API" dashboard

| Panel                                                           | What it shows                                                           |
| --------------------------------------------------------------- | ----------------------------------------------------------------------- |
| Programs up                                                     | How many of the 4 programs Prometheus can reach (4 = all running)       |
| Requests per second                                             | All API requests, per second, over the last minute                      |
| Server error rate                                               | % of requests that failed with a 5xx error (last 5 minutes)             |
| Response time (p95)                                             | 95% of requests were faster than this                                   |
| Dead-letter events                                              | Events that failed 3 times and were parked on `food-orders-dead-letter` |
| Orders paid / Failed payments / Assistant questions (last hour) | Business numbers                                                        |
| Orders paid and failed payments                                 | The same two numbers as a chart over time                               |
| Requests per second, by endpoint                                | Which pages and actions are busiest                                     |
| Errors per second, by status code                               | 4xx (customer mistakes, e.g. 401, 404) and 5xx (our errors)             |
| Response time (p95), by endpoint                                | Which endpoints are slow                                                |
| Slowest endpoints                                               | Average time per endpoint over the last 15 minutes                      |
| CPU used / Memory used, by program                              | How hard each program is working                                        |

Two alerts are set up in Grafana (**Alerting > Alert rules**): **Server error rate above 5%** for 2 minutes, and **A SnackTrack program is down** for 1 minute. Each one says what to do.

The dashboard is saved as JSON in `observability/grafana/dashboards/snacktrack-api.json` (dashboards as code). To change it: edit it in Grafana, then **Export > Export as JSON** and replace that file.
