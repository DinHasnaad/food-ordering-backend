# SnackTrack

_Every restaurant, every cuisine, tracked to your door._

SnackTrack is a food ordering website, aimed at quick food and snacks, where customers find restaurants near them, order from one restaurant at a time, pay, and follow their order live until it arrives. Restaurant owners manage their own restaurants and menus, and an admin approves them and sets the platform fees.

This repo is the **backend** (FastAPI + PostgreSQL). The frontend lives in [food-ordering-frontend](https://github.com/DinHasnaad/food-ordering-frontend).

## Main features (MVP)

- Find restaurants by browser location or postcode, filtered by cuisine
- Browse menus without an account; sign up or log in (email or Google) only when ordering
- Dish sizes (for example Small, Medium, Large pizza) and food labels: Vegetarian, Non-veg, Vegan, Halal and Non-halal
- Allergen information on every dish (the 14 UK allergens, such as nuts, seafood and egg) and a "free from" filter
- Cart (one restaurant at a time), checkout with a clear price breakup, test card payment
- Order status moved along automatically by Kafka: Placed, Paid, Preparing, Out for delivery, Delivered
- **Live delivery countdown** on My orders, worked out from each dish's prep time (set by the restaurant) plus pickup and travel time
- Ratings: 1 to 5 stars after delivery
- Three roles: customer, restaurant owner and admin
- Deployed on AWS (EC2, RDS, S3) with Terraform

## Customer journey (happy path)

1. Anyone can open the website and browse; no account is needed to look around.
2. The home page shows a search bar. As the customer types their postcode, matching postcodes appear and they pick the right one (or they allow the browser to use their location instead).
3. Restaurants that deliver to that area are listed, nearest first, with cuisine filters.
4. The customer opens a restaurant, sees the menu with sizes, diet and halal labels and allergens, and presses Add to cart.
5. If they are not logged in, they sign up or log in (email or Google) and come straight back with the dish in the cart.
6. At checkout their address and phone are filled in from their profile, and they see the full price breakup.
7. They pay with a test (fake) payment and see a green "Order confirmed" banner.
8. My orders shows a **live countdown**, for example "Arriving in 1:30", ticking every second while the status moves from Preparing to Out for delivery to Delivered.
9. After delivery they rate the restaurant.

## Known limitations

- **Test payment only.** No real card is taken; a test payment service says yes or no, so the full flow can be shown safely. Cash on delivery is deliberately not offered, because it is open to fake orders.
- **Postcode, not full address.** The search suggests full postcodes (free, from postcodes.io). Picking a house number and street needs paid Royal Mail address data, so the delivery address is typed in once and kept on the profile.
- **The restaurant is simulated.** A background process moves each order from Preparing to Delivered, so no real restaurant or driver is involved.
- **Estimated times.** The countdown is an estimate from prep time, pickup and distance, not live traffic. In the demo a speed setting runs the clock faster so a whole order fits in about 2 minutes.
- **No live driver map.** The customer sees the countdown and status, not a moving driver.
- **Location needs a secure address.** Browsers only share location on https or localhost, so on a plain http server only the postcode search works.
- **Internet needed for postcodes.** If postcodes.io is down, the search shows a friendly message instead of failing.
- **Sample data.** Restaurants, dishes and photos are sample data until real owners add their own.
- **Cloud costs.** The AWS resources are created with Terraform for the demo and removed afterwards to keep costs down.

## Tech stack

| Area              | Tools                                                 |
| ----------------- | ----------------------------------------------------- |
| API               | Python, FastAPI, Pydantic                             |
| Database          | PostgreSQL, SQLAlchemy, Alembic, MongoDB              |
| Security          | OAuth2 + JWT, Google login, CORS, CSRF, rate limiting |
| Events            | Kafka (retry and dead-letter queue)                   |
| Testing and CI    | pytest, Jenkins, Bandit, pip-audit                    |
| Running and cloud | Docker Compose, AWS (EC2, RDS, S3), Terraform         |

## Epics

| Epic                          | What it covers                                                                       |
| ----------------------------- | ------------------------------------------------------------------------------------ |
| 1. Sign up, login and profile | accounts, login, roles                                                               |
| 2. Restaurants and menus      | location, restaurants, menus, sizes, labels, allergens, search, ratings              |
| 3. Checkout                   | cart, orders, price breakup, payment, live status and countdown                      |
| 4. Restaurant owner and admin | owner tools (menus, prices, prep times, allergens, photos), approvals, platform fees |
| 5. AWS deployment             | safe AWS setup, Terraform, deploy                                                    |

## Sprints

| Sprint | Goal                            | Dates                     |
| ------ | ------------------------------- | ------------------------- |
| 1      | Customer can sign up and browse | 9 to 16 Dec 2026          |
| 2      | Customer can order and pay      | 17 to 24 Dec 2026         |
| 3      | Owner, admin and AWS            | 25 Dec 2026 to 5 Jan 2027 |

Every story is a GitHub issue with acceptance criteria, an epic label and a sprint milestone. See the [issues](https://github.com/DinHasnaad/food-ordering-backend/issues) and [milestones](https://github.com/DinHasnaad/food-ordering-backend/milestones).

## Run it on your laptop

You need Python, PostgreSQL and a free Stripe account in test mode.

1.  Make a virtual environment and install the packages:

```

python -m venv .venv

.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt

```

2.  Create an empty PostgreSQL database called `food_ordering`.
3.  Copy `.env.example` to a new file called `.env` and fill in your own values:

| Setting | What it is |

| --- | --- |

| `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_NAME` | Your PostgreSQL login and database |

| `JWT_SECRET_KEY` | A long random secret used to sign login tokens |

| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | From Google Cloud, for "Continue with Google" |

| `STRIPE_SECRET_KEY` | Stripe **test** secret key (starts `sk_test_`) |

`.env` holds secrets, so it is never committed to GitHub. 4.
Build the tables and sample data: `python -m alembic upgrade head` 5.
Start the API: `python -m uvicorn app.main:app --reload`, then open http://127.0.0.1:8000/docs 6.
Run the tests: `python -m pytest`
**Test payments:** card `4242 4242 4242 4242` always succeeds and `4000 0000 0000 0002` is always declined. Use any future expiry date and any 3-digit security code. No real money is taken.

## How the code is organised

Route (takes the request) → Service (business rules) → Repository (talks to the database), with one file per epic in each layer.

## Where it runs

- **While it is being built (Sprints 1 and 2):** on the developer's laptop, with Docker Compose starting the database, Kafka, the backend and the consumers.
- **Final version (Sprint 3):** on AWS in the London region: the backend on EC2, the database on RDS and dish photos in S3, all created with Terraform.

## What happens when a part fails

SnackTrack is built so that one part failing does not take the whole shop down (design for failure). The admin's **System health** page (`/admin/health`) shows which part is down, what customers notice and what to do.

| Part that fails                                        | What customers notice                                  | How the app copes                                                                                                                  | What to do                                                                   |
| ------------------------------------------------------ | ------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| PostgreSQL (main database)                             | Can't log in, browse or pay                            | Friendly 503 "please try again in a minute"; reconnects by itself when it is back (`pool_pre_ping`)                                | Start PostgreSQL. On AWS: RDS Multi-AZ fails over to a standby automatically |
| Kafka                                                  | Live ticks, bell and emails are late                   | Orders save and payments still succeed; events are sent when Kafka is back                                                         | `docker compose up -d kafka`                                                 |
| A Kafka consumer (status mover, notifications, emails) | Its part stops (orders don't move, no bell, no emails) | The API keeps working; the consumer catches up on missed events when it starts                                                     | Start the consumer again                                                     |
| One bad event                                          | Nothing (other orders carry on)                        | Retried 3 times, then kept on the dead-letter topic                                                                                | Kafka UI, topic `food-orders-dead-letter`: read the error, fix, send again   |
| MongoDB                                                | No new bell messages                                   | Pages still load; the bell shows nothing new                                                                                       | `docker compose up -d mongodb`                                               |
| Redis                                                  | Forgot password doesn't work                           | Clear 503 message; everything else works                                                                                           | `docker compose up -d redis`                                                 |
| Stripe                                                 | Can't pay right now                                    | 503 "try again"; nothing saved or charged. A payment taken but not saved is checked with Stripe again, so nothing is charged twice | Check the Stripe status page / dashboard                                     |
| postcodes.io / OS Places                               | Less exact addresses                                   | Circuit breaker stops calling it; falls back to the postcode area                                                                  | Nothing; it recovers by itself                                               |
| OpenAI / knowledge database                            | The assistant is unavailable                           | Only the assistant answers 503                                                                                                     | Check the OpenAI key / `docker compose up -d knowledge-db`                   |
| Prometheus, Grafana, Tempo or Loki                     | Nothing                                                | The app carries on; metrics, traces and logs are sent in the background and are simply missing for that time                       | `docker compose up -d`                                                       |

## Observability (see what the app is doing)

When something goes wrong, three kinds of data answer three questions. Grafana shows all three on one screen.

| Kind                                     | Tool                  | Question it answers               | Example                                                                        |
| ---------------------------------------- | --------------------- | --------------------------------- | ------------------------------------------------------------------------------ |
| Metrics (numbers over time)              | Prometheus            | Is something wrong, and how much? | Error rate, response time, orders paid, dead-letter count                      |
| Traces (one piece of work, step by step) | Tempo + OpenTelemetry | Where did it go wrong?            | One payment: API → SQL queries → Kafka → status mover → notifications → emails |
| Logs (what the code wrote)               | Loki                  | Why did it go wrong?              | "attempt 1 of 3 failed for ST-10027: Could not send email"                     |

Everything runs in Docker (`docker compose up -d`) and is set up from files in `observability/` (provisioning), so the dashboard, data sources and alerts appear with no clicking.

| What                     | Address                            | Notes                                                                                     |
| ------------------------ | ---------------------------------- | ----------------------------------------------------------------------------------------- |
| Grafana                  | http://localhost:3000              | Opens on the "SnackTrack API" dashboard. Click **Sign in** (admin / admin) to use Explore |
| Prometheus               | http://localhost:9090              | **Status > Targets** shows the 4 programs it reads (API + 3 consumers)                    |
| API health               | http://localhost:8000/health       | PostgreSQL, Kafka, MongoDB, Redis: `ok` or `degraded` (503 if PostgreSQL is down)         |
| API metrics              | http://localhost:8000/metrics      | Raw numbers that Prometheus reads every 15 seconds                                        |
| Admin System health page | http://localhost:5173/admin/health | The same health in plain English, with what to do (admin login)                           |

Switch traces and logs on in `.env` (empty = off, which is what the tests use):

```
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
LOKI_URL=http://localhost:3100
```

### Follow one order (trace and logs)

1. Pay for an order in SnackTrack.
2. Grafana > **Explore** > pick **Tempo** > **TraceQL**, type `{ name =~ ".*confirm-payment" }`, press Shift+Enter.
3. Click the newest **Trace ID**. The waterfall shows the API request, every SQL query, the Kafka publish and the 3 consumers, all in one trace. The trace ID travels in the Kafka message header `traceparent`.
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
