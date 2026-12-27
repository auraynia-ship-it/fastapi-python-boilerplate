[![Deploy with Vercel](https://vercel.com/button)](https://vercel.com/new/clone?repository-url=https%3A%2F%2Fgithub.com%2Fvercel%2Fexamples%2Ftree%2Fmain%2Fpython%2Ffastapi&demo-title=FastAPI&demo-description=Use%20FastAPI%20on%20Vercel%20with%20Serverless%20Functions%20using%20the%20Python%20Runtime.&demo-url=https%3A%2F%2Fvercel-plus-fastapi.vercel.app%2F&demo-image=https://assets.vercel.com/image/upload/v1669994600/random/python.png)

Run these in PowerShell:
Get-Process python | Stop-Process -Force
python -m uvicorn main:app --host 127.0.0.1 --port 8000

Then open: 
http://127.0.0.1:8000/docs

If you want it to keep running in the background:
Start-Process -FilePath python -ArgumentList '-m','uvicorn','main:app','--host','127.0.0.1','--port','8000' -WorkingDirectory 'c:\Users\hpsma\fastapi-python-boilerplate' -WindowStyle Hidden


# FastAPI + Vercel

This example shows how to use FastAPI on Vercel with Serverless Functions using the [Python Runtime](https://vercel.com/docs/concepts/functions/serverless-functions/runtimes/python).

## Project layout

- `app/main.py` defines the FastAPI application.
- `app/cron_jobs/` contains scheduled job entry points; `app/shipment_edd/`
  contains shipment business logic.
- `app/config/`, `app/database/`, `app/storage/`, and `app/health/` hold shared
  settings and integrations.
- `app/shopify/` contains Shopify webhook and Meta attribution logic.
- `shopify_tools/` contains the standalone product document and Shopify catalog
  scripts. Run them from the repository root, for example
  `python -m shopify_tools.upload_products --shop <shop-url>`.
- `scripts/shopify/` contains Shopify webhook test utilities.
- `db/migrations/` contains ordered database migrations.

The root `main.py` is retained as a local Uvicorn entry point; the Vercel
function at `api/index.py` imports the app from `app/main.py`. New application
code should import from the packages above.

## Shipment Movement and EDD Monitoring

The daily movement concerns job includes open shipments whose EDD has passed.
These appear in the movement concerns CSV and job results with the reason
`EDD breached and shipment is still open`; there is no separate EDD breach cron
or report now. Older EDD job and breach tables remain in the database schema
for compatibility and are still covered by data retention.

## Shopify Orders Webhooks and Meta Purchase CAPI

Shopify sends `ORDERS_CREATE` deliveries to `POST /webhooks/shopify/orders-create`.
The handler validates `X-Shopify-Hmac-Sha256` against the raw request body and
stores the complete event in `public.shopify_webhook_events`. COD purchases are
sent to Meta at 60% of Shopify `total_price`. Recognized prepaid orders (PayU and
Razorpay by default) are sent at 100% as soon as Shopify creates the order,
including when `financial_status` is still `pending`.

The existing `ORDERS_CREATE` subscription is sufficient for this behavior; an
`ORDERS_PAID` subscription is not required. Shopify delivery IDs are deduplicated,
and a Postgres order lock plus a stable Meta `event_id` prevents a second Purchase
for an order. Failed Meta delivery returns HTTP 503 so Shopify retries; inspect
`meta_status`, `meta_error`, `meta_attempts`, and `meta_response` in the database
when troubleshooting.

The customer-account pixel can retrieve the already-sent Purchase parameters with
`POST /api/meta/browser-purchase-lookup`, sending the 32-character Shopify order
token in a JSON body. The endpoint only returns orders whose webhook event has
already been accepted by Meta; it returns the persisted event ID/value and the
Purchase content fields, plus customer matching values for the account-page
pixel's Meta Advanced Matching initialization. The response contains raw contact
and address matching values; the order token is treated as a bearer secret, so
the route does not log it and responses disable caching. CORS includes
`https://account.auraynia.com` for the customer-account pixel. Shopify's sandbox
can send requests with the opaque `null` origin; that origin is allowed only on
the Meta pixel helper routes, not across the rest of the API.

The storefront pixel can save Meta browser attribution before checkout using
`POST /api/meta/browser-attribution` with `cart_token`, plus `_fbc` and `_fbp`
cookie values when available. A URL `fbclid` can be converted to Meta's `fbc`
format (`fb.1.<timestamp_ms>.<fbclid>`) when `_fbc` is not yet present. The API
stores a SHA-256 hash of the Shopify cart token and expires attribution after
90 days. The order webhook matches that hash against the Fastrr
`shopifyCartToken` note attribute (or Shopify `cart_token`). When those are
missing but the signed order payload has a `fbclid` in `landing_page_url`, the
webhook derives `fbc` and stores it under a hash of the order key instead. Since
the order payload has no original click timestamp, this fallback uses order
creation time as an approximation. Raw click/browser identifiers are never
written to application logs. IP address and user agent also fall back to
Fastrr's `ipv4_address` and `user_agent` note attributes.

Example request:

```json
{"order_token":"<32-character-order-token>"}
```

The response is suitable for `fbq("track", "Purchase", parameters, {eventID})`.
The browser and CAPI event IDs must match exactly for Meta deduplication.

Configure these deployment environment variables:

- `SHOPIFY_CLIENT_SECRET`: Shopify app client secret for validating webhook HMAC.
- `META_PIXEL_ID`: Meta Dataset/Pixel ID.
- `META_ACCESS_TOKEN`: Meta Conversions API access token; never commit it.
- `META_GRAPH_API_VERSION`: optional, defaults to `v26.0`.
- `META_EVENT_SOURCE_URL`: optional HTTPS fallback; defaults to `https://auraynia.com/`.
- `META_PREPAID_GATEWAYS`: optional comma-separated allowlist; defaults to `PayU,Razorpay`.
- `META_TEST_FLAG`: set to `TRUE` to route all Meta CAPI events to Test Events.
- `META_CAPI_TEST_EVENT_CODE`: Meta's test event code. Required when
  `META_TEST_FLAG=TRUE`; it can also authorize one-off signed requests that carry
  the matching `X-Meta-Test-Event-Code` header.

Apply `db/migrations/002_shopify_webhook_events.sql`,
`db/migrations/003_shopify_meta_capi.sql`, and
`db/migrations/004_shopify_meta_attribution.sql`, and
`db/migrations/005_shopify_meta_attribution_order_key.sql` using the existing
`POST /api/shipments/edd-breaches/db/migrate` endpoint or run the SQL directly.
The `scripts/shopify/send_webhook_test.py` helper marks its payload as a test
order, so it is stored but deliberately does not generate a Meta Purchase. To
send all events to Meta Test Events, set `META_TEST_FLAG=TRUE` and
`META_CAPI_TEST_EVENT_CODE` in the deployment environment. To send one synthetic
Purchase instead, keep the flag off, set the test code in Vercel and locally,
then run `python .\scripts\shopify\send_webhook_test.py --meta-test`. This test
uses a unique synthetic order ID.

### Orders With Discounts

List Shiprocket orders with a discount greater than zero in a date range. The
endpoint returns `202 Accepted` with a `job_id` and `status_url`; poll the status
URL for progress and the final result:

```bash
GET /api/orders/discounted?from=2026-09-01&to=2026-09-30
GET /api/orders/discounted/runs/{job_id}
```

The response includes each matching order's ID, AWB, delivery status, discount,
`partial_cod_collected`, and `shipping_amount`. If the payload omits a separate
shipping charge, the endpoint derives it from the order total and net subtotal,
accounting for whether taxes are included.
Job status and results are stored in Supabase and require migration
`010_discounted_orders_jobs.sql` to be applied. Migration
`011_service_role_table_grants.sql` grants the app's server-side Supabase role
Data API access to its tables.

Vercel Cron runs the status summary, discounted orders, and movement
concerns jobs daily. Movement concerns includes open shipments past their EDD,
along with stuck shipments and concerning carrier statuses. Status summary and discounted orders use the previous
30 complete calendar days, ending yesterday in `EDD_JOB_TIMEZONE`; movement
concerns uses its normal daily scan. The schedules in `vercel.json` are 20:00
IST for status summary, 19:00 IST for discounted orders, and 21:00 IST for
movement concerns; data retention runs at 09:30 IST.
Set `CRON_SECRET` in Vercel so its scheduled requests can authenticate. The
remaining cron routes use the same secret. Vercel Cron runs only on production deployments.

To find stuck, slow-moving, or EDD-breached shipments:

```bash
POST /api/shipments/movement-concerns/run
```

This endpoint returns `202 Accepted` with a `job_id` and `status_url`. Poll
`GET /api/shipments/movement-concerns/runs/{job_id}` for the run status, report
URL, and stored concern details. Completed non-dry runs upload the CSV to Vercel
Blob when `BLOB_READ_WRITE_TOKEN` is configured. Job runs and concern rows are
stored in Supabase; apply pending migrations before using this endpoint.

To return only AWB codes:

```bash
POST /api/shipments/movement-concerns/run?awb_only=true
```

The shipment status summary endpoint also runs asynchronously. It returns
`202 Accepted` with a `job_id` and `status_url`; poll the status URL for the
final summary. It reads `SHIPMENT_STATUS_SUMMARY_SKUS` from the environment
and accepts only `from` and `to` dates in the request.
Configure comma-separated `display name:channel SKU` pairs; entries sharing a
display name are combined into one section, and each section lists its SKU IDs.
Matching checks Shiprocket `products` and channel `order_items`. The request
accepts only `from` and `to` dates. Job tracking requires Supabase and migration
`009_shipment_status_summary_jobs.sql`. The result and completion email contain
separate packet, RTO, and ignored-status breakdowns for each configured display
name. Each SKU section also shows only the RTO rate, calculated using orders
whose Shiprocket `data[n].created_at` is before the four-day cutoff:
`RTO / (delivered + RTO) * 100`. Recent orders are excluded from this rate;
when no delivered or RTO orders qualify, the rate is shown as `N/A`. When Gmail SMTP is configured, a completion email containing the full
summary result and job ID is sent after the result is saved. Set these
environment variables in the deployment (or `.env` locally):

```env
GMAIL_APP_EMAIL=your-gmail-address@gmail.com
GMAIL_APP_PASSWORD=your-16-character-google-app-password
SHIPMENT_STATUS_SUMMARY_EMAIL_TO=recipient1@example.com,recipient2@example.com
SHIPMENT_STATUS_SUMMARY_SKUS=Jewellery Chocolate:48297641869364,Bangle Box:BB-0024,Bangle Box:BB-0026
DISCOUNTED_ORDERS_EMAIL_TO=orders@example.com
SHIPMENT_MOVEMENT_CONCERNS_EMAIL_TO=shipping@example.com
SHIPROCKET_ESCALATION_EMAIL_TO=pink@example.com
APP_BASE_URL=https://your-production-domain.example
```

Separate multiple recipients with commas or semicolons.
The additional `*_EMAIL_TO` settings route completion emails for
`/api/orders/discounted` and `/api/shipments/movement-concerns/run`. The
movement concerns email includes EDD breach findings. These use the same Gmail
SMTP credentials above and accept comma-separated recipient lists.
The movement concern CSV and completion email also include signed, one-use links
to send a Shiprocket escalation or mark an AWB manually resolved. Configure
`SHIPROCKET_ESCALATION_EMAIL_TO` for escalation delivery and `APP_BASE_URL` for
absolute action links. The links are signed with `CRON_SECRET` and expire after
30 days. An AWB recorded in `shipment_concern_actions` is omitted from later
movement-concern runs.
Separate SKU entries with commas and put a colon between each display name and
its Shiprocket channel SKU. Entries with the same display name are grouped into
one report, matching any of their listed SKU values.

To test SMTP delivery independently, configure a long random
`EMAIL_TEST_ENDPOINT_TOKEN` and call the protected test endpoint. It sends a
message only to the configured recipient list:

```env
EMAIL_TEST_ENDPOINT_TOKEN=use-a-long-random-secret
```

```bash
curl -X POST http://localhost:8000/api/notifications/email/test \
  -H "X-Email-Test-Token: use-a-long-random-secret"
```

Create the app password in the Google Account used as `GMAIL_APP_EMAIL` and
keep it secret. A job completes even if its recipient setting is empty; in that
case, no email is sent for that job.

```http
GET /api/shipments/status-summary?from=YYYY-MM-DD&to=YYYY-MM-DD
GET /api/shipments/status-summary/runs/{job_id}
```

Operational checks:

```bash
GET /api/shipments/edd-breaches/health
POST /api/shipments/edd-breaches/db/migrate
```

The health endpoint verifies Supabase config, Supabase REST reachability, required
`public` tables, and Shiprocket credentials. The migration endpoint applies
pending SQL files from `db/migrations/` using `POSTGRES_URL_NON_POOLING` or
`POSTGRES_URL`, and records successful filenames in `public.app_migrations`.

Vercel runs it every day at `03:30 UTC` / `09:00 IST` through `vercel.json`.

The data retention cron runs at `GET /api/jobs/data-retention/run` each day at
`04:00 UTC` / `09:30 IST`. It deletes rows older than seven days from the
application tables using `created_at`, while preserving `public.app_migrations`.
Apply `db/migrations/006_data_retention_timestamps.sql` through the existing
migration endpoint before the retention cron runs. This also adds missing
`created_at` / `updated_at` columns and timestamp indexes.

### Vercel Routing

On Vercel, the FastAPI app is served from `api/index.py`, so:

- API base: `/api`
- Swagger UI: `/api/docs`
- OpenAPI JSON: `/api/openapi.json`

The root URL `/` is a static page (`public/index.html`) that redirects to `/api/docs`.

The movement-concerns endpoint:

- fetches Shiprocket orders for the configured lookback window
- refreshes shipment tracking activities from Shiprocket in batches of up to 50 AWBs
- flags open shipments that are stuck, near EDD with stale movement, past EDD, or carrying concerning carrier statuses
- skips shipments with status `Out for Pickup` or `Pickup Scheduled`
- the status URL returns `movement_concerns_found`, report paths, and stored concern details
- when started with `awb_only=true`, the status URL returns `awb_codes` without the full concern list
- stores each run in `shipment_movement_concern_job_runs` and each detected concern in `shipment_movement_concerns`
- includes AWB, severity, reason list, EDD, last movement date, days since last movement, courier, and current status for each concern

Run this SQL in Supabase before enabling the cron:

```text
db/migrations/001_shipment_edd_breach.sql
```

Tables created:

- `shipment_snapshots`: latest known state per AWB, including EDD/delivery/RTO dates and raw Shiprocket payload

Useful environment variables:

```bash
SHIPROCKET_TOKEN=
SHIPROCKET_EMAIL=
SHIPROCKET_PASSWORD=
SUPABASE_URL=
SUPABASE_SERVICE_ROLE_KEY=
EDD_JOB_TIMEZONE=Asia/Kolkata
SHIPROCKET_ORDER_WINDOW_DAYS=30
SHIPROCKET_MAX_PAGES=20
SHIPROCKET_PER_PAGE=100
EDD_REPORT_DIR=reports
EDD_REPORT_BLOB_PREFIX=shipment-reports
EDD_REPORT_BLOB_ACCESS=public
BLOB_READ_WRITE_TOKEN=
LOG_LEVEL=INFO
```

For Shiprocket auth, either provide `SHIPROCKET_TOKEN` directly or provide both
`SHIPROCKET_EMAIL` and `SHIPROCKET_PASSWORD` for an API user so the app can log
in and refresh the token automatically.

For Vercel deployments, set `SHIPROCKET_EMAIL` and `SHIPROCKET_PASSWORD` in the
Vercel project environment variables for Production, Preview, and Development as
needed. The local `.env` file is only used on your machine and is not deployed to
Vercel. Prefer credentials over a pasted `SHIPROCKET_TOKEN`, because Shiprocket
tokens expire and the app can only refresh them when both credentials are
available.

Shiprocket access tokens are cached in process memory across the serviceability
endpoint and shipment jobs. The cache expires five minutes before a JWT's
`exp` time, or after nine days when the token has no readable expiry. A 401
clears the cached token and triggers a fresh login. On Vercel, this cache is
local to each warm function instance, so cold starts and separate instances may
authenticate independently.

The movement concerns run creates a CSV report for every completed run,
including days with no concerns. If `BLOB_READ_WRITE_TOKEN` is configured, the
CSV is uploaded to Vercel Blob and the API response includes `report_blob_url`.
Dry runs skip blob uploads.

Blob uploads use Vercel Blob's HTTP API directly, so they do not depend on the
Python Vercel SDK being installed. Redeploy after changing code or environment
variables.

Useful log lines to check in Vercel Runtime Logs after triggering the job:

- `shipment_movement_concern_job_started` shows whether blob config is present.
- `shipment_movement_concern_job_completed` shows how many concerns were found.

For local testing:

```bash
curl -X POST "http://localhost:3000/api/shipments/movement-concerns/run?dry_run=true"
curl -X POST "http://localhost:3000/api/shipments/movement-concerns/run?dry_run=true&awb_only=true"
curl "http://localhost:3000/api/shipments/lost-packets?from=2026-10-01&to=2026-10-25"
curl "http://localhost:3000/api/shipments/lost-packets/runs/<job_id>"
curl "http://localhost:3000/api/shipments/edd-breaches/health"
curl -X POST "http://localhost:3000/api/shipments/edd-breaches/db/migrate"
```

The lost-packets job fetches Shiprocket orders in the requested date range,
keeps orders whose status is `Lost`, and returns AWB and order/customer details
from the status URL. Each row includes SKU IDs and names matched from
`SHIPMENT_STATUS_SUMMARY_SKUS`; unmatched SKUs are labeled `Unmatched`. The
completion email includes the same SKU details. It uses the shared Gmail SMTP
settings (`GMAIL_APP_EMAIL` and `GMAIL_APP_PASSWORD`) to the comma-separated
`LOST_PACKETS_EMAIL_TO` recipients. Apply
`db/migrations/012_lost_packets_jobs.sql` before using the endpoint.

## Demo

https://vercel-plus-fastapi.vercel.app/

## How it Works

This example uses the Asynchronous Server Gateway Interface (ASGI) with FastAPI to enable handling requests on Vercel with Serverless Functions.

## Running Locally

```bash
npm i -g vercel
vercel dev
```

Your FastAPI application is now available at `http://localhost:3000`.

## One-Click Deploy

Deploy the example using [Vercel](https://vercel.com?utm_source=github&utm_medium=readme&utm_campaign=vercel-examples):

[![Deploy with Vercel](https://vercel.com/button)](https://vercel.com/new/clone?repository-url=https%3A%2F%2Fgithub.com%2Fvercel%2Fexamples%2Ftree%2Fmain%2Fpython%2Ffastapi&demo-title=FastAPI&demo-description=Use%20FastAPI%20on%20Vercel%20with%20Serverless%20Functions%20using%20the%20Python%20Runtime.&demo-url=https%3A%2F%2Fvercel-plus-fastapi.vercel.app%2F&demo-image=https://assets.vercel.com/image/upload/v1669994600/random/python.png)
