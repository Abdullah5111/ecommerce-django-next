# Audit

Code audit of the storefront across payments, orders, returns, cart, coupons,
auth, uploads, realtime (Channels) and the frontend API contract. Findings
below are confirmed from the code; each fixed item has a regression test.

**Backend tests run only in CI** (GitHub Actions, Python 3.12 + Postgres 16).
The dev machine this audit ran on has no working Python/Django toolchain, so
no backend test was run locally. Frontend checks (`tsc`, `next build`,
`vitest`) were run locally and again in CI.

Severity: **Critical** exploitable security / payment error / major data loss ·
**High** broken core purchase flow or incorrect money/stock · **Medium**
meaningful functional or a11y defect · **Low** minor.

## Confirmed defects — payments, orders, returns (fixed in PR #14)

| ID | Sev | Area | Reproduction | Expected | Actual | Root cause | File:line | Fix | Test |
|----|-----|------|--------------|----------|--------|------------|-----------|-----|------|
| P-1 | High | Payment / mock isolation | Deploy with `DEBUG=False` but no (or misspelled) `STRIPE_SECRET_KEY`; create an order; `POST /api/orders/{id}/pay/` | Paying refuses — payments aren't configured | Order marked **paid with no charge** | Mock mode = "no Stripe key", with no explicit opt-in | `backend/payments/gateway.py:26`, `backend/orders/views.py:95` | Mock mode requires `PAYMENTS_MOCK` (defaults to `DEBUG`); otherwise pay/intent return 503 | `payments/tests.py` MockIsolationTests |
| P-2 | High | Payment / webhook | Pending order; customer starts card payment; order is cancelled (customer, or `release_expired_orders` after 30 min) before Stripe confirms; `payment_intent.succeeded` arrives | Charge is refunded (or never happens) | Webhook sees non-pending order and returns — **customer charged for a cancelled order**, stock already released | `_mark_paid` returns early for any non-pending status; unpaid cancel leaves the PaymentIntent open | `backend/payments/views.py:43`, `backend/orders/transitions.py:105` | Unpaid cancel cancels the open intent (best-effort); webhook refunds any succeeded intent that isn't the one the order was paid with | `payments/tests.py` StrayPaymentTests |
| P-3 | High | Payment / webhook | Order paid; a stale tab confirms a second intent for the same order | Second charge refunded | Ignored — **double charge** | Same early return as P-2 | `backend/payments/views.py:43` | Covered by P-2's stray-payment refund | `payments/tests.py` StrayPaymentTests |
| P-4 | Medium | Refunds | Staff refunds a return (or customer cancels a paid order); Stripe refund succeeds; the surrounding DB transaction then rolls back; staff retries | One refund | **Second Stripe refund** issued | `Refund.create` has no idempotency key and runs inside the DB transaction | `backend/payments/gateway.py:125` | Idempotency key per refund purpose (`cancel-<order>`, `return-<return>`) | `payments/tests.py` refund idempotency tests |
| P-6 | Medium | Login redirect | Visit `/login?next=/%5Cevil.example` and sign in | Land on `/` | Earlier guard only rejected `//`; browsers treat `/\` as `//` → **off-site redirect** | Hand-rolled check missed the backslash form | `frontend/app/login/page.tsx` | `lib/safeNext.ts` rejects both | `lib/__tests__/safeNext.test.ts` |
| P-5 | Low | Order creation | `POST /api/orders/` with `"quantity": 0` lines | 400 | Order created; a zero-item order still pays the shipping fee | `OrderItemSerializer.quantity` inherits `min_value=0` from `PositiveIntegerField` | `backend/orders/serializers.py:12` | `min_value=1` | `orders/tests.py` |

## Fixed earlier (PRs #11–#13)

| ID | Sev | Area | Defect | Fix |
|----|-----|------|--------|-----|
| A-1 | High | Coupons / totals | Quote ignored variants → checkout showed a different total from the one charged | Variant-aware quote (#11) |
| A-2 | High | Settings | `DEBUG=True`, `ALLOWED_HOSTS=*`, known `SECRET_KEY` as code defaults | Secure defaults + fail-closed check (#11) |
| A-3 | High | Coupons | Pay → cancel → refund released the coupon redemption → one-use coupons reusable forever | Refunded cancels keep the redemption (#12) |
| A-4 | Medium | Auth / OTP | Non-ASCII OTP crashed `hmac.compare_digest` (500) | Input validation (#11) |
| A-5 | Medium | Checkout UI | Pay screen showed the stale quote, not the charged total | Server order total (#11) |
| A-6 | Medium | Push / security | Any URL accepted as push endpoint → server-side request to internal hosts | HTTPS + push-service host allowlist (#13) |
| A-7 | Medium | Auth | Token refresh + logout unthrottled | Shared per-IP bucket (#13) |
| A-8 | Low | Cart | Out-of-stock / non-positive adds persisted 0-quantity lines | Guard in shared add path (#13) |
| A-9 | Low | Cart | Non-numeric ids → 500 on add/merge/delete | `_as_id` at every entry point (#13) |

## Fixed after the audit

| ID | Sev | Area | Defect | Fix | Test |
|----|-----|------|--------|-----|------|
| R-1 | Medium | Refunds / disputes | Refunds and chargebacks made in the Stripe dashboard never reached the order, so `refunded_total` was wrong and returns could refund the same money again | Webhook handles `charge.refunded` (records only the part above `refunded_total`, sets `refunded` / `partially_refunded`, notifies the customer) and `charge.dispute.created` / `.closed` (logged on the order timeline) | `payments/tests.py` DashboardRefundTests, DisputeTests |
| R-2 | Medium | Throttles / OTP | Throttles and phone OTPs lived in per-process `LocMemCache`: with several workers, limits were per process and an OTP could be checked by a process that never stored it | The cache is Redis whenever `REDIS_URL` is set (compose sets it); LocMem only as the dev/test fallback | none: config only, CI runs the LocMem path |
| R-3 | Medium | Auth / phone OTP | Phone send-code and verify were unthrottled. A new code every 30s, with 5 guesses each, allowed ~10 guesses a minute with no ceiling, and each send would be a paid SMS to any number | Per-user throttles: `auth-phone-send` 5/hour, `auth-phone-verify` 10/hour | `accounts/tests.py` PhoneOtpThrottleTests |
| R-4 | Medium | Auth / sessions | A password reset blacklisted refresh tokens, but access tokens already issued kept working for up to 2h, over HTTP and WebSocket | `User.tokens_valid_after` is set on reset; `RevocableJWTAuthentication` (DRF default) and the WebSocket middleware refuse tokens issued at or before it | `accounts/tests.py` PasswordResetRevokesSessionsTests, `chat/tests.py` ChatSocketTests |
| R-5 | Low | Push | Anyone who learned another user's push endpoint URL could re-register it to their own account, cutting the owner off from their push notifications | Moving an endpoint to another account requires the subscription's `auth` secret (only the subscribing browser has it); otherwise 409 | `notifications/tests.py` endpoint re-binding tests |
| R-6 | Medium | Refunds | Cancel and return refunds called Stripe inside the DB transaction: a rollback after Stripe refunded left money returned with no record of it until a retry | Outbox: a pending `payments.Refund` row is written in the transaction and sent to Stripe by a Celery task after commit (row lock + idempotency key), with a Beat sweep for retries and a `failed` state after 5 attempts | `payments/tests.py` RefundOutboxTests |
| R-7 | Medium | Auth / XSS | Access and refresh tokens sat in localStorage, so any XSS bug could read them and carry the session (7-day refresh) away | Refresh token moved to an httpOnly cookie scoped to `/api/auth/`; access token kept in memory only; cookie use requires `X-Requested-With` (CORS preflight), legacy localStorage tokens are deleted | `accounts/tests.py` RefreshCookieTests, `lib/__tests__/session.test.ts` |
| R-8 | High | Live chat | The browser only ever opened `/ws/notifications/`, which ignores client frames and isn't in the chat groups — live messages, typing, read receipts and presence never reached the chat widget or staff inbox (messages showed only after a reload). Backend tests passed because they dialled `/ws/chat/` directly | The frontend dials `/ws/chat/`, and the chat consumer also joins the user's notification group, so one socket per tab carries both | `chat/tests.py` notification-on-chat-socket tests, `lib/__tests__/realtime.test.ts` |
| R-9 | Medium | Availability / Redis | A Redis outage made every rate-limited endpoint (login, register, password reset, tokens) return 500, and phone verification could 500 or text an unstored code | Default cache tolerates outages (reads miss, writes skip: rate limits off, pages uncached); phone codes on a strict alias return 503 and are stored before they are texted; Redis calls time out in ~1s | `core/tests.py` RedisOutageTests, TolerantRedisCacheTests; `accounts/tests.py` PhoneOtpOutageTests |
| R-10 | Low | Auth / logs | The WebSocket URL carried the JWT access token (`?token=`), so every server and proxy access log recorded a usable token | One-time, 30s tickets from `POST /api/auth/ws-ticket/` (strict cache, used up by the handshake); `?token=` is no longer accepted | `accounts/tests.py` WsTicketTests, `chat/tests.py` ticket handshake tests, `lib/__tests__/realtime.test.ts` |
| R-11 | High | Payments / Stripe SDK | Upgrading stripe-python past 15 would have failed every real webhook (`StripeObject` stopped being a dict, and the handlers use `.get()`), and past 13 removing a saved card would crash (`stripe.error` was removed). CI stayed green because the tests mock Stripe. The SDK upgrade would also have moved the Stripe API version silently | Webhooks verify the signature with the SDK, then parse the JSON into plain dicts; catch `stripe.InvalidRequestError`; API version pinned via `STRIPE_API_VERSION` (`2025-02-24.acacia`) | `payments/tests.py` WebhookSignatureTests (real HMAC signatures, no mock), StripeApiVersionPinTests |

## Verified correct

- Stock can't oversell: conditional `UPDATE … WHERE stock >= qty` per line, inside the order transaction.
- Server prices every order; client sends only product/variant/quantity.
- Pay and webhook are idempotent (`select_for_update` + transition check); the paid amount is checked against the order total.
- Returns: remaining units re-checked under a row lock, so overlapping returns can't double-restock or over-refund; refunds capped at merchandise − discount + tax.
- Orders, returns and chat threads are scoped to their owner; staff-only actions are `IsAdminUser` at the API and gated at the WebSocket layer.

## Unverified risks

- **Permanently failed refunds**: `refunded_total` and the order/return status are set when a refund is queued. If Stripe rejects it 5 times the `payments.Refund` row is `failed`, the order timeline flags it, and `ADMINS` get an email (order, amount, last error); the totals still count it as refunded until staff resolve it. Staff find these at Admin → Payments → Refunds (filter status = failed) and can "Retry selected failed refunds" (same idempotency key, so no double refund) once the cause is fixed. With `ADMINS` unset, nobody is emailed.
- **No rate limits during a Redis outage** (accepted trade-off, R-9): while Redis is down, login and password-reset attempts aren't limited. Phone verification still refuses. Alert on `/api/ready/` so the window stays short.
- **Pillow GHSA-rr9w-vmjp-9cg9** (13.0.0, no fixed release yet): a crash in `ImageMath` divide/modulo. Not reachable: uploads only go through `Image.open().verify()` and `ImageField` validation. Ignored by ID in CI's pip-audit; drop the ignore when Pillow ships a fix.

## Verification

Last refreshed 2026-12-24, CI run 51511758411 on `main` (`8ecb603`).

| Check | Where | Result |
|-------|-------|--------|
| `ruff check .` (0.17.3) | local + CI | pass |
| `pip-audit -r requirements.txt` (2.10.1) | local + CI | pass (1 advisory ignored, above) |
| `python manage.py check --deploy --fail-level WARNING` (production-shaped env) | CI | pass |
| `python manage.py makemigrations --check --dry-run` | CI | pass |
| `python manage.py test` (Postgres 16, in-memory cache/channels) | CI | **480 tests OK** |
| `python manage.py test` (Postgres 16 + real Redis 7) | CI | **480 tests OK** |
| `npm audit --omit=dev --audit-level=high` | local + CI | pass (0 vulnerabilities, dev included) |
| `npx tsc --noEmit` (TypeScript 6.0) | local + CI | pass |
| `npm run lint` (ESLint 9, `eslint . --max-warnings 0`) | local + CI | pass |
| `npm test` (vitest) | local + CI | 59 tests, 15 files pass |
| `npx next build` (Next.js 16, Turbopack) | local + CI | pass |

Not run: real Stripe charges or Stripe API calls (payment paths use a mocked
Stripe client; webhook signature checks use real HMAC signatures), browser/e2e
flows, and anything needing a deployed instance.

**Deploy note:** a keyless demo running with `DEBUG=False` must set
`PAYMENTS_MOCK=True`, or checkout returns 503 (intended — see P-1).

## Known backlog (not defects)

Live deployment · real flash-sale backend · product Q&A · referral codes ·
store credit / BNPL · live carrier tracking · broader frontend tests
(component/e2e).
