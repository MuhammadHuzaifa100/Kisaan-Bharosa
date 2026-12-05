# Kisaan Bharosa

A web app for checking agricultural inputs before you pay for them.

The idea comes from a grain market in Punjab. A grower gets handed a 50 kg sack of "Sona
Urea" at 6,900 rupees when the notified price is 4,650. The stitching has no security
ribbon, the dealer will not write a receipt, and the only thing the grower can do is
argue. I wanted the phone in his pocket to be worth something in that moment.

So: photograph the bag, the app reads what is printed on it, compares that against a
reference registry of licensed products and notified prices, and if something is wrong it
lets you file a complaint that has a reference number an inspector can act on. The same
pipeline works on a crop instead of a bag. Photograph a leaf, get the visible symptoms and
what to do about them.

I started this at an AI hackathon in Pakistan and kept picking at it afterwards. It is a
student project, not a product.

## What is actually in it

FastAPI and SQLAlchemy on the server, SQLite for storage, and one server-rendered HTML
page with plain JavaScript on the front. No React, no bundler, no build step. You clone
it, install the requirements and run uvicorn.

The vision work is done by Google Gemini. Gemini is optional: with no API key the app
still starts, still accepts photographs, and stores them as "pending analysis" that you
can re-run later from the record page. That was the first thing I had to get right,
because a demo with no key should not look broken.

## The rule I kept coming back to

A verdict is never invented. If the model fails, the record says it failed. It does not
fall back to "likely authentic" to keep the demo looking good.

Every error path in `/api/scans/analyze` leaves the verdict columns empty and tells the
caller why:

| What went wrong | HTTP | Code |
|---|---|---|
| No API key configured | 503 | `ANALYSIS_UNAVAILABLE` |
| Key was rejected | 503 | `ANALYSIS_AUTH_FAILED` |
| Model name retired or not enabled for the key | 503 | `ANALYSIS_MODEL_UNAVAILABLE` |
| Quota or rate limit | 503 | `ANALYSIS_RATE_LIMITED` |
| Provider timed out | 504 | `ANALYSIS_TIMEOUT` |
| Model answered with something that is not a report | 502 | `ANALYSIS_BAD_RESPONSE` |

A photo that is too blurry to read is a separate case: the model is told to answer
`INCONCLUSIVE`, and there is a test that checks an inconclusive answer does not get
upgraded to authentic somewhere down the line.

## Overview of the parts

**Upload.** The image is decoded in memory first and the real format is read from the
bytes, not from the filename. Only JPEG, PNG and WEBP get written to disk, under a name
the app generates. This exists because the upload folder is served by the browser, so a
file called `receipt.html` must never land in it.

**Analysis.** Gemini gets the image plus a fixed instruction and has to answer with JSON
matching the schema in `app/schemas/scan.py`. The model name and the latency are stored
alongside the result.

**Registry.** A searchable list of inspect records: reference number, product, verdict,
confidence, timestamp. A farmer sees their own; an inspector sees everything.

**Directory.** Notified prices, subsidy amounts and licence numbers for the products in
the seed data, public and no login required, since the whole point is checking a price
while standing in front of the dealer.

**Complaints.** Dealer name, location, product, batch, what looked wrong. Anyone can
file one, signed in or not. Only staff can move a case between statuses.

**Accounts.** JWT in a bearer header, bcrypt passwords. Registration always creates a
farmer account. The first inspector is created at startup from
`BOOTSTRAP_INSPECTOR_EMAIL`, because otherwise there is no way to get staff access at all.

## Running it locally

```bash
python -m venv .venv
.venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env         # add GEMINI_API_KEY if you have one
uvicorn main:app --reload
```

Then open <http://127.0.0.1:8000>. Interactive API docs are at `/docs` and a health check
that actually pokes the database is at `/health`.

If you want to see the inspector side, set `BOOTSTRAP_INSPECTOR_EMAIL` and a password of
at least 12 characters in `.env` before starting. An "Inspector Analytics" tab appears
once you log in as that account.

Docker works too:

```bash
docker compose up --build
```

Or build and run manually:

```bash
docker build -t kisaan-bharosa .
docker run -p 8000:8000 --env-file .env kisaan-bharosa
```

## Security Practices

This project employs several security measures:

- **bcrypt password hashing**: Passwords are hashed with bcrypt before storage;
  never stored in plaintext.
- **JWT bearer tokens**: Access protected via `Authorization: Bearer <token>`;
  tokens signed with HS256 using a secret from `.env`.
- **Rate limiting**: Per-account sliding-window limits (12 requests/60s for analysis,
  5 complaints/600s) configured in `.env`. Note: limits are in-process; multiple
  uvicorn workers require Redis for consistent enforcement.
- **File size validation**: Maximum 15 MB upload limit enforced both client-side
  (image dimensions 320×320–4000×4000px, brightness checks) and server-side
  (`MAX_UPLOAD_BYTES=15728640` in `.env`).
- **Non-root Docker user**: The Dockerfile drops to a `kisaan` user (UID 10001);.
  uploaded files and database are owned by this account.
- **X-Content-Type-Options: nosniff** and **X-Frame-Options: DENY** headers
  added by FastAPI middleware.
- **SQLite limitation**: Development uses SQLite for convenience. For production
  deployment, migrate to PostgreSQL (e.g., Neon or Supabase free tier) via
  `DATABASE_URL` to avoid write-lock issues under concurrent access.
- **Custom schema migrations**: The `app/database.py` migration logic handles the
  1.0 → 1.1 table rebuild at startup. For production, replace with Alembic migrations.

## Tests

```bash
python -m pytest -q
```

70 tests, no API key needed. Gemini is faked at its own boundary, so the tests check the
contract the app depends on (what comes back gets stored as-is, what cannot come back
never becomes a verdict) rather than whatever the vendor's API does this week.

There are also tests for the schema upgrade from the first version of the record table.
That one is worth having: the upgrade runs at startup, so if it breaks, every upload
turns into a 500 and the failure looks like a bug in the upload code.

## Layout

```
main.py                 app factory, static mounts, health check
app/
  config.py             settings, read once from .env
  database.py           engine, sessions, the 1.0 -> 1.1 table rebuild
  models/               User, OfficialProduct, ScanRecord, FraudReport
  schemas/              request and response models, DiagnosticReport
  routers/              auth, scans, reports, directory, analytics
  services/
    auth_service.py     hashing, tokens, bootstrap inspector, dependencies
    analysis/           provider, prompt, error taxonomy
    rate_limit.py       in-process sliding window
    uploads.py          decode, validate, store
  seed.py               the sample registry

templates/index.html    the single page
static/                 js, css, uploaded photos at runtime
tests/                  70 tests
```

## Things that are not finished

- **The registry is made up.** Prices, subsidy figures and licence numbers in
  `app/seed.py` are illustrative, put together for the demo. They are not gazette
  notifications and should not be quoted to anyone. A real deployment would import the
  current list from the regulator.
- **Rate limiting is per process.** Two uvicorn workers means two separate budgets. It
  needs Redis before it means anything at scale.
- **SQLite is one writer.** Fine for a single inspector on a laptop. The startup table
  rebuild is SQLite-only, so moving to Postgres means writing a real migration first.
- **One handwritten migration, no Alembic.** It was enough for one schema change. It will
  not be enough for the next one.
- **A browser-made verdict cannot be verified by the server.** There is a fallback path
  that runs a model in the visitor's own browser through Puter.js, for people who want to
  try an analysis without me paying for API calls. The server checks the shape of what
  comes back and labels it as browser-supplied, but it cannot prove the model actually
  looked at the photo. That limitation is why Pydantic validation, ownership checks and
  the "this record already has a verdict" check all happen before anything is stored.
- **No email verification, no password reset, no account deletion.**
- The frontend pulls Tailwind and Puter.js from CDNs, so it needs a working connection to
  look right.

## If I come back to it

Import the real price list instead of the seed data. Add an audit trail on complaints so
  the queue shows who changed a status and when. Move the rate limiter to Redis. And split
  the vision call: a cheap pass that only looks for the printed price and licence number,
  and the expensive model reserved for photos that pass that.

