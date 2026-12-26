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
