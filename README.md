# Kisaan Bharosa

A grower in a grain market is handed a 50 kg sack of "Sona Urea" at PKR 6,900 when the
notified ceiling is 4,650, the stitching has no security ribbon, and the dealer will not
issue a receipt. Right now the only way to act on that is to argue about it.

Kisaan Bharosa turns that moment into a record. Photograph the bag with a phone, get a
structured read of what is printed on it, compare it against a reference registry of
licensed products and notified prices, and file a complaint that an inspector can act on.
The same pipeline handles crop specimens: photograph a leaf, get the visible symptoms and
the treatment threshold for the crop.

Started as a hackathon build. The vision model is Google Gemini; the rest is FastAPI,
SQLAlchemy and a server-rendered single-page frontend with no build step.

## How a scan works

1. **Upload.** The image is decoded in memory, its real format is read from the bytes
   rather than the filename, and only JPEG, PNG and WEBP are written to disk under a
   generated name.
2. **Analyse.** If a Gemini key is configured, the image and a fixed instruction go to the
   vision model, which must answer with JSON matching `DiagnosticReport`. The latency and
   the model name are stored with the result.
3. **Decide.** If the model could not produce a schema-valid report, the record is stored
   as `FAILED` with the reason and *no verdict*. If the photo is not clear enough, the
   model itself is instructed to answer `INCONCLUSIVE`.

A scan record can therefore exist without a verdict, which is why the record schema was
relaxed in 1.1 and why `verdict` is nullable in the database.

## The one rule the code is built around

**A verdict is never invented.** Every failure path in `app/services/analysis/` maps to an
error that leaves the verdict columns empty:

| Failure | HTTP | Code |
|---|---|---|
| No key configured | 503 | `ANALYSIS_UNAVAILABLE` |
| Key rejected | 503 | `ANALYSIS_AUTH_FAILED` |
| Model retired / unavailable | 503 | `ANALYSIS_MODEL_UNAVAILABLE` |
| Provider quota exhausted | 503 | `ANALYSIS_RATE_LIMITED` |
| Provider timeout | 504 | `ANALYSIS_TIMEOUT` |
| Model replied with something that is not an audit | 502 | `ANALYSIS_BAD_RESPONSE` |

The test suite pins this, including a case that asserts an `INCONCLUSIVE` answer is not
upgraded to `VERIFIED AUTHENTIC`.

## Design notes

- **Two analysis paths, one schema.** A visitor with no server key can still run a model
  in their own browser through Puter.js. That report is validated against the same
  Pydantic schema and stored with `verdict_source = "browser"` and
  `analysis_model = "puter.js:<model>"`, so the register can label it as browser-supplied
  and never render it as server evidence.
- **The browser cannot write into someone else's record.** Both the ownership check and
  the "record already has a verdict" check happen before anything is stored; a foreign id
  returns 404 rather than 403 so ids cannot be probed.
- **Uploads never trust the client.** `static/uploads` is served by the browser, so the
  file extension comes from the decoded image, not from `Content-Type` or the filename.
  An `.svg` or `.html` upload is rejected before it reaches the directory.
- **Billing is bounded.** Analysis costs money per call, so the endpoint has a per-account
  sliding window and returns `Retry-After`. The complaint register accepts anonymous
  filings and has its own, slower limit.
- **Registration cannot mint staff.** The sign-up body is ignored for `role`; inspectors
  are created only from `BOOTSTRAP_INSPECTOR_EMAIL` at startup, which is also the only
  place a 12-character minimum is enforced.

## Running it

```bash
python -m venv .venv
.venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # then set GEMINI_API_KEY if you have one
uvicorn main:app --reload
```

Open <http://127.0.0.1:8000>. The portal works with no key at all: uploads are stored as
`PENDING_ANALYSIS` and can be re-run later from the record page once a key is added. With
`BOOTSTRAP_INSPECTOR_EMAIL` and a password of at least 12 characters set in `.env`, that
account is created on the first start and can move complaints through the queue.

Docker works too:

```bash
docker build -t kisaan-bharosa .
docker run -p 8000:8000 --env-file .env kisaan-bharosa
```

## Tests

```bash
python -m pytest -q
```

70 tests, no API key required. The provider is faked at its boundary
(`GeminiProvider.analyze`), so the suite asserts the contract rather than the vendor's
behaviour: what the engine returns is stored verbatim, and what it cannot return never
becomes a verdict. The upgrade path from the 1.0 schema has its own tests, because a
broken migration turns every upload into a 500.

## Project layout

```
main.py                     app factory, static mounts, health
app/
  config.py                 settings, read once from .env
  database.py               engine, session, 1.0 -> 1.1 table upgrade
  models/                   User, OfficialProduct, ScanRecord, FraudReport
  schemas/                  request/response models, DiagnosticReport
  routers/                  auth, scans, reports, directory, analytics
  services/
    auth_service.py         hashing, JWTs, bootstrap inspector, dependencies
    analysis/               provider, prompt, error taxonomy
    rate_limit.py           in-process sliding window
    uploads.py              decode, validate, store
  seed.py                   sample reference registry
static/                     frontend (no build step)
templates/index.html        portal markup
tests/                      70 tests
```

## Known limitations

- **The registry is sample data.** Prices, subsidy amounts and licence numbers in
  `app/seed.py` are illustrative, compiled for the demo. They are not gazette
  notifications and should not be quoted to a grower. A real deployment imports the
  current list from the regulator.
- **Rate limits are per process.** Two uvicorn workers get two independent budgets. Move
  the store to Redis before scaling out.
- **SQLite is a single writer.** Fine for one inspector and a demo, not for a district
  office. Swapping `DATABASE_URL` to Postgres works, but the startup table rebuild is
  SQLite-only and would need a real migration there.
- **One hand-written migration, no Alembic.** Adequate at this size, not at the next one.
- **A browser verdict is unverifiable by the server.** It is schema-checked and labelled,
  and that is the ceiling of what this design can promise.
- **No email verification, no password reset, no account deletion.**
- The frontend loads Tailwind and Puter.js from CDNs, so it needs a network connection to
  render properly.

## What I would do next

Replace the seed registry with an import from the regulator's published list, add an
audit trail per record (who changed a complaint's status and when), move the rate limiter
to Redis, and add a second, cheaper pass that only checks the printed price and licence
number so the expensive vision call is reserved for ambiguous cases.
