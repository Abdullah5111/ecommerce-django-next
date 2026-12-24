# Deployment — Google Cloud Run

This deploys the backend and frontend as two Cloud Run services backed by a single Cloud SQL Postgres instance. The backend serves via daphne (ASGI), which the realtime WebSocket channel requires — Cloud Run supports WebSocket sessions natively.

## Prerequisites

- `gcloud` CLI authenticated (`gcloud auth login`)
- A GCP project with billing enabled
- Roles required: `roles/run.admin`, `roles/cloudbuild.builds.editor`, `roles/cloudsql.admin`, `roles/artifactregistry.admin`, `roles/secretmanager.admin`

## 1. Set variables

```bash
export PROJECT_ID=your-project
export REGION=us-central1
export REPO=ecommerce
export SQL_INSTANCE=ecommerce-db
gcloud config set project $PROJECT_ID
```

## 2. Enable APIs

```bash
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  sqladmin.googleapis.com \
  secretmanager.googleapis.com \
  cloudscheduler.googleapis.com
```

## 3. Create Artifact Registry

```bash
gcloud artifacts repositories create $REPO \
  --repository-format=docker \
  --location=$REGION
```

## 4. Provision Cloud SQL (Postgres 16)

```bash
gcloud sql instances create $SQL_INSTANCE \
  --database-version=POSTGRES_16 \
  --tier=db-f1-micro \
  --region=$REGION

gcloud sql databases create ecommerce --instance=$SQL_INSTANCE
gcloud sql users create ecommerce --instance=$SQL_INSTANCE --password=$(openssl rand -base64 24 | tr -d '/+=')
```

Note the connection name: `PROJECT_ID:REGION:SQL_INSTANCE`.

## 5. Store secrets

```bash
echo -n "$(openssl rand -base64 48)" | gcloud secrets create django-secret --data-file=-
echo -n "your-db-password"            | gcloud secrets create db-password    --data-file=-
```

**Stripe (optional).** Leave these unset and checkout runs in mock mode — fine for
a demo. To take real (test-mode) card payments, store the keys and expose them to
the backend service as `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`, and
`STRIPE_WEBHOOK_SECRET`:

```bash
echo -n "sk_test_..."   | gcloud secrets create stripe-secret-key     --data-file=-
echo -n "whsec_..."     | gcloud secrets create stripe-webhook-secret --data-file=-
# publishable key is not sensitive; pass it as a plain env var
```

Then point a Stripe webhook endpoint at `https://<backend-url>/api/payments/webhook/`
and use its signing secret for `STRIPE_WEBHOOK_SECRET`. Subscribe it to
`payment_intent.succeeded`, `charge.refunded`, `charge.dispute.created` and
`charge.dispute.closed`. Create the endpoint with API version
`2025-02-24.acacia`, the one the backend pins (`STRIPE_API_VERSION`): Stripe
formats webhook payloads with the endpoint's version, so the two should match.

**Web Push (optional).** Leave unset and in-app notifications + emails still work;
the browser-push subscribe UI just hides. To enable it, generate a VAPID keypair
(`python -m py_vapid --gen`) and expose `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`,
and `VAPID_ADMIN_EMAIL` to the backend (store the private key as a secret):

```bash
echo -n "<vapid-private-key>" | gcloud secrets create vapid-private-key --data-file=-
# public key + admin email are not sensitive; pass them as plain env vars
```

**SMS for phone verification (optional).** Without a provider, the profile
page's "verify phone" step returns 503; nothing else depends on it. To send real
codes with Twilio, set `SMS_BACKEND=twilio` and expose `TWILIO_ACCOUNT_SID`,
`TWILIO_AUTH_TOKEN` (store it as a secret) and either `TWILIO_FROM_NUMBER` or
`TWILIO_MESSAGING_SERVICE_SID`:

```bash
echo -n "<twilio-auth-token>" | gcloud secrets create twilio-auth-token --data-file=-
```

Never set `SMS_BACKEND=console` in production — it writes codes to the logs.

**Google sign-in (optional).** Leave unset and the Google button hides. To enable
it, create an OAuth 2.0 Client ID (Web application) in the Google Cloud console,
add the deployed frontend origin to *Authorized JavaScript origins*, and pass the
client ID to the backend as `GOOGLE_OAUTH_CLIENT_ID` (not sensitive — a plain env
var). The frontend reads it from `/api/auth/google/config/`, so no frontend env
is needed.

**Redis (required for more than one instance).** Set `REDIS_URL` (e.g. a
Memorystore instance reached over a VPC connector) and the backend uses it for the
cache — rate limits and phone sign-in codes — and the WebSocket channel layer.
Without it each instance keeps its own: limits are per instance, a code sent from
one instance fails verification on another, and live updates don't cross
instances. A single instance works without it, and the deploy pipeline caps the
service at one (`--max-instances=1`) until `_REDIS_URL` or `_REDIS_URL_SECRET`
is set. Setup: step 6, "Redis (Memorystore)".
Running with `DEBUG` off and no `REDIS_URL` raises system-check warning
`core.W001` (in `migrate`, `check --deploy`, the migration job's logs) and logs
the same warning when the server starts. For a deliberate single-instance
deploy, silence it with `SILENCED_SYSTEM_CHECKS_EXTRA=core.W001` in `_EXTRA_ENV`.

If Redis goes down after deploy, the site keeps serving: cached pages come
from the database and **rate limits switch off** until Redis recovers (a
"Redis cache unavailable" warning is logged once a minute). Phone
verification returns 503, live WebSocket updates stop, and `/api/ready/`
reports `cache: unavailable`, so alert on that probe. See ARCHITECTURE.md,
"When Redis is down".

**Media bucket (required for uploads).** Unlike the options above, this one is not
safe to skip: user uploads (profile avatars, review photos) go to local disk
without it, and **Cloud Run's filesystem is ephemeral and per-instance** — so
uploads disappear on the next redeploy and are invisible to other instances while
they last. Create a bucket and grant the runtime service account write access:

```bash
gcloud storage buckets create gs://$PROJECT_ID-media --location=$REGION
gcloud storage buckets add-iam-policy-binding gs://$PROJECT_ID-media \
  --member="serviceAccount:$(gcloud projects describe $PROJECT_ID \
      --format='value(projectNumber)')-compute@developer.gserviceaccount.com" \
  --role=roles/storage.objectAdmin
```

Then pass `GS_BUCKET_NAME=$PROJECT_ID-media` to the backend (a plain env var —
credentials come from the runtime service account, so there is no key to store).
Objects are written with a public-read ACL and stable, unguessable URLs.

## 6. Deploy backend

[`backend/cloudbuild.yaml`](../backend/cloudbuild.yaml) builds the image, **runs
migrations** as a Cloud Run Job (`ecommerce-migrate`, before the new code takes
traffic; a failed migration stops the deploy), deploys the API service, and
deploys the scheduled-task jobs below. Run it from the repo root:

```bash
# ^##^ switches the substitution separator to ##, so the comma-separated lists
# inside _EXTRA_ENV / _EXTRA_SECRETS survive.
gcloud builds submit \
  --config backend/cloudbuild.yaml \
  --substitutions="^##^_REGION=$REGION##_REPO=$REPO##_CLOUDSQL_INSTANCE=$PROJECT_ID:$REGION:$SQL_INSTANCE\
##_EXTRA_ENV=ALLOWED_HOSTS=<backend-host>,STRIPE_PUBLISHABLE_KEY=pk_test_...\
##_EXTRA_SECRETS=STRIPE_SECRET_KEY=stripe-secret-key:latest,STRIPE_WEBHOOK_SECRET=stripe-webhook-secret:latest"
```

Every deploy **replaces** the service's env vars and secrets with what the build
passes, so all configuration goes in `_EXTRA_ENV` (comma-separated `KEY=VALUE`)
and `_EXTRA_SECRETS` (`ENV=secret:version`). Settings added later with
`gcloud run services update` are dropped by the next deploy. A single value that
contains commas (e.g. two CORS origins) needs gcloud's
[alternate delimiter](https://cloud.google.com/sdk/gcloud/reference/topic/escaping)
inside `--set-env-vars` too.

### Redis (Memorystore)

Without Redis the service is capped at one instance (rate limits, phone codes,
presence and WebSocket groups are per instance). To scale out, give it a
Memorystore for Redis instance, reached over a Serverless VPC Access connector.
One Redis serves everything: the cache on database 1 and the WebSocket channel
layer and chat presence on database 0 (`REDIS_CACHE_DB` / `REDIS_CHANNELS_DB`).

**1. Enable the APIs and create the instance.** A 1 GB Basic-tier instance on
Redis 7 is plenty for this app; turn on AUTH so the network alone isn't the
only lock:

```bash
gcloud services enable redis.googleapis.com vpcaccess.googleapis.com

gcloud redis instances create ecommerce-redis \
  --region=$REGION --tier=basic --size=1 \
  --redis-version=redis_7_0 --network=default \
  --enable-auth

REDIS_HOST=$(gcloud redis instances describe ecommerce-redis --region=$REGION --format='value(host)')
REDIS_AUTH=$(gcloud redis instances get-auth-string ecommerce-redis --region=$REGION --format='value(authString)')
```

**2. Create the connector** that lets Cloud Run reach the instance's private IP
(any unused `/28` in the VPC):

```bash
gcloud compute networks vpc-access connectors create ecommerce-connector \
  --region=$REGION --network=default --range=10.8.0.0/28
```

**3. Store the URL as a secret.** With AUTH the password is part of the URL,
so pass it through Secret Manager, not a plain env var:

```bash
echo -n "redis://:${REDIS_AUTH}@${REDIS_HOST}:6379/0" \
  | gcloud secrets create redis-url --data-file=-
```

The database number in the URL doesn't matter: the app points the cache and the
channel layer at their own databases (`core/redis_urls.py`).

**4. Deploy** (step 6) with `_REDIS_URL_SECRET=redis-url` and
`_VPC_CONNECTOR=ecommerce-connector` added to the substitutions. That lifts the
one-instance cap. (`_REDIS_URL` takes a plain URL instead, for an instance
without AUTH; set one of the two, not both — the build stops if you do.)

**Check it:** `GET /api/ready/` should report `"cache": "ok"` and
`"channel_layer": "ok"`, and the `core.W001` "REDIS_URL is not set" warning
should be gone from the migration job's logs.

**Eviction.** Keep Memorystore's default `maxmemory-policy` of `volatile-lru`:
under memory pressure Redis then evicts only keys that carry an expiry. Every
key this app writes expires (catalog pages 5 min, rate-limit windows, phone
codes 10 min, WebSocket tickets 30 s, presence sets, channel-layer messages and
groups) except `catalog:cache_version`, which must not — losing it would
revive stale catalog pages — and is never evicted under this policy. Evicting
a rate-limit window or a phone code is harmless (a limit restarts; the user
requests a new code). Don't pick an `allkeys-*` policy.

**TLS (optional).** To also encrypt traffic inside the VPC, create the
instance with in-transit encryption. Clients then connect with `rediss://` on
port 6378 and must trust the instance's own CA, which isn't in the system trust
store. The app passes `REDIS_SSL_CA_CERTS` (a PEM path) to all three Redis
clients — cache, channel layer and chat presence:

```bash
gcloud redis instances create ecommerce-redis … --enable-auth \
  --transit-encryption-mode=SERVER_AUTHENTICATION

# The CA, stored as a secret and mounted into the container as a file.
gcloud redis instances describe ecommerce-redis --region=$REGION \
  --format='value(serverCaCerts[0].cert)' \
  | gcloud secrets create redis-ca --data-file=-

echo -n "rediss://:${REDIS_AUTH}@${REDIS_HOST}:6378/0" \
  | gcloud secrets create redis-url --data-file=-
```

Then deploy with, in addition to step 4's flags,
`_EXTRA_SECRETS=/secrets/redis-ca/ca.pem=redis-ca:latest` (a file mount, used by
the service and the jobs) and `REDIS_SSL_CA_CERTS=/secrets/redis-ca/ca.pem` in
`_EXTRA_ENV`. Without the CA the TLS handshake fails verification and
`/api/ready/` reports the cache and channel layer unavailable. Memorystore
rotates its CA; when it does, add the new certificate as a new version of
`redis-ca` and redeploy.

**Cost (rough, us-central1 — check current pricing):** a 1 GB Basic instance
is on the order of $35/month; the VPC connector runs at least two small
instances, roughly $10–15/month.

### Scheduled tasks

Locally, Celery Beat runs the periodic tasks. Cloud Run has no Beat (and no
RabbitMQ — without a broker, tasks such as email run inline in the request), so
the build deploys each periodic task as a Cloud Run Job running its management
command. Trigger them with Cloud Scheduler once:

```bash
SA=$(gcloud iam service-accounts list --filter="displayName:Compute Engine default" --format='value(email)')
for job in "release-expired-orders */5 * * * *" \
           "retry-pending-refunds */5 * * * *" \
           "prune-stripe-events 0 3 * * *"; do
  set -- $job; name=$1; shift
  gcloud scheduler jobs create http "ecommerce-$name" \
    --location=$REGION --schedule="$*" --http-method=POST \
    --uri="https://run.googleapis.com/v2/projects/$PROJECT_ID/locations/$REGION/jobs/ecommerce-$name:run" \
    --oauth-service-account-email="$SA"
done
```

| Job | Schedule | Why |
|-----|----------|-----|
| `ecommerce-release-expired-orders` | every 5 min | returns stock held by unpaid orders |
| `ecommerce-retry-pending-refunds` | every 5 min | finishes refunds whose Stripe call failed |
| `ecommerce-prune-stripe-events` | daily | trims the webhook de-duplication table |

## 7. Deploy frontend

`NEXT_PUBLIC_API_URL` is compiled into the browser bundle, so it is a **build
argument** — setting it on the running service has no effect.
[`frontend/cloudbuild.yaml`](../frontend/cloudbuild.yaml) passes it to the
Docker build and also sets `INTERNAL_API_URL` for server-side rendering:

```bash
gcloud builds submit \
  --config frontend/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_REPO=$REPO,_API_URL=https://<backend-host>/api,_SITE_URL=https://<frontend-host>
```

## 8. Wire CORS

Once both URLs exist, redeploy the backend (step 6) with the frontend origin in
`_EXTRA_ENV`: `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` and `FRONTEND_URL`
set to `https://<frontend-host>`, and `ALLOWED_HOSTS` to the backend host.

**Sign-in cookie.** The refresh token is an httpOnly cookie the API sets for
the storefront, so the two must be able to share it:

- **Recommended:** map custom domains on one site (`shop.example.com` and
  `api.example.com`, via Cloud Run domain mappings or a load balancer). The
  default `AUTH_COOKIE_SAMESITE=Lax` then just works.
- **Two `*.run.app` URLs:** each is its own site (`run.app` is a public
  suffix), so the cookie is third-party. Add `AUTH_COOKIE_SAMESITE=None` to
  `_EXTRA_ENV`; browsers that block third-party cookies (Safari by default)
  will still drop it, and those users are signed out on every page load.

## HTTPS

With `DEBUG` off the backend redirects plain HTTP to HTTPS, marks its session
and CSRF cookies Secure, and sends HSTS. It trusts Cloud Run's
`X-Forwarded-Proto` to tell which requests arrived over HTTPS
(`SECURE_TRUST_FORWARDED_PROTO`; turn it off if nothing in front of daphne
sets that header). `/api/health/` and `/api/ready/` are exempt from the
redirect for internal probes.

HSTS starts at **1 hour** (`SECURE_HSTS_SECONDS=3600`). Once every part of the
domain is served over HTTPS, raise it to a year via `_EXTRA_ENV`
(`SECURE_HSTS_SECONDS=31536000`, and `SECURE_HSTS_INCLUDE_SUBDOMAINS=true` if
all subdomains are HTTPS too). Browsers remember the max-age, so a long value
is hard to take back.

## Health and readiness

- `GET /api/health/` — liveness: the process is up. Touches nothing, so a
  database or Redis outage never makes Cloud Run kill and restart a healthy
  container.
- `GET /api/ready/` — readiness: checks the database and, when `REDIS_URL` is
  set, the Redis cache and channel layer. 200 when all answer, otherwise 503
  with e.g. `{"status": "unavailable", "checks": {"database": "ok", "cache":
  "unavailable", "channel_layer": "ok"}}`. Failure details go to the logs only.

Point a Cloud Monitoring uptime check (or your external monitor) at
`/api/ready/` to be alerted when a dependency is down, and use `/api/health/`
for any liveness probe.

## Staff alerts

Set `ADMINS` on the backend (and the worker, which issues refunds) to the
people who should hear about problems, e.g.
`ADMINS="Ops <ops@example.com>,owner@example.com"`. They get an email when a
refund fails for good (Stripe rejected it 5 times; it waits in Admin →
Payments → Refunds), and with `DEBUG=False` Django's 500-error reports.
`SERVER_EMAIL` is the sender (defaults to `DEFAULT_FROM_EMAIL`), and a real
`EMAIL_BACKEND` must be configured. Unset, nothing is sent.

## Costs (rough)

- Cloud Run: free tier covers small demos
- Cloud SQL db-f1-micro: ~$8/mo
- Artifact Registry storage: pennies
- Memorystore Redis 1 GB Basic + VPC connector (only once you scale past one
  instance): very roughly $45–50/mo together; see "Redis (Memorystore)"
