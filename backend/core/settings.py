from datetime import timedelta
from decimal import Decimal
from email.utils import getaddresses
from pathlib import Path

from corsheaders.defaults import default_headers
from decouple import Csv, config

from core.redis_urls import fail_fast_retry as redis_fail_fast_retry
from core.redis_urls import tls_options as redis_tls_options
from core.redis_urls import with_db as redis_with_db

BASE_DIR = Path(__file__).resolve().parent.parent

# Secure defaults: an install that forgets its .env fails closed instead of
# running with DEBUG on, a wildcard host list, and a known secret key.
SECRET_KEY = config("SECRET_KEY", default="dev-insecure-change-me")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1,testserver", cast=Csv())
if not DEBUG and SECRET_KEY == "dev-insecure-change-me":
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured(
        "SECRET_KEY is still the development placeholder — set a real one "
        "before running with DEBUG=False."
    )

# HTTPS hardening, on whenever DEBUG is off; each one can be overridden.
# Behind Cloud Run (or any TLS-terminating proxy) the app sees plain HTTP plus
# X-Forwarded-Proto, so trust that header — only safe when the proxy sets it
# (disable SECURE_TRUST_FORWARDED_PROTO if daphne is exposed directly).
if config("SECURE_TRUST_FORWARDED_PROTO", default=not DEBUG, cast=bool):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = config("SECURE_SSL_REDIRECT", default=not DEBUG, cast=bool)
# Platform probes often call these over plain HTTP inside the network.
SECURE_REDIRECT_EXEMPT = [r"^api/health/$", r"^api/ready/$"]
SESSION_COOKIE_SECURE = config("SESSION_COOKIE_SECURE", default=not DEBUG, cast=bool)
CSRF_COOKIE_SECURE = config("CSRF_COOKIE_SECURE", default=not DEBUG, cast=bool)
# HSTS starts short (1h): a long max-age is hard to take back if some part of
# the domain isn't on HTTPS yet. Raise to 31536000 (1 year) once it is.
SECURE_HSTS_SECONDS = config("SECURE_HSTS_SECONDS", default=0 if DEBUG else 3600, cast=int)
SECURE_HSTS_INCLUDE_SUBDOMAINS = config("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False, cast=bool)
SECURE_HSTS_PRELOAD = config("SECURE_HSTS_PRELOAD", default=False, cast=bool)
# `check --deploy` (run in CI) warns while subdomains/preload are off; that is
# a deliberate default here (see HSTS above), not an oversight.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"] + config(
    "SILENCED_SYSTEM_CHECKS_EXTRA", default="", cast=Csv()
)  # e.g. core.W001 for a deliberate single-instance deploy without Redis

INSTALLED_APPS = [
    # daphne must be first so its runserver (ASGI) wins over staticfiles'.
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "django_filters",
    "drf_spectacular",
    "accounts",
    "products",
    "orders",
    "coupons",
    "returns",
    "cart",
    "wishlist",
    "payments",
    "notifications",
    "chat",
    # Project-level app for the deployment checks (core/checks.py).
    "core",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "core.urls"
WSGI_APPLICATION = "core.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DB_ENGINE = config("DB_ENGINE", default="sqlite")
if DB_ENGINE == "postgres":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": config("DB_NAME"),
            "USER": config("DB_USER"),
            "PASSWORD": config("DB_PASSWORD"),
            "HOST": config("DB_HOST", default="db"),
            "PORT": config("DB_PORT", default="5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Uploaded media (avatars, review photos). Local disk by default; set
# GS_BUCKET_NAME to use Google Cloud Storage — required on Cloud Run, whose
# filesystem is ephemeral and per-instance.
GS_BUCKET_NAME = config("GS_BUCKET_NAME", default="")

# STORAGES and the legacy STATICFILES_STORAGE settings are mutually exclusive
# (Django raises ImproperlyConfigured), so whitenoise is configured here.
STORAGES = {
    "default": {
        "BACKEND": (
            "storages.backends.gcloud.GoogleCloudStorage"
            if GS_BUCKET_NAME
            else "django.core.files.storage.FileSystemStorage"
        ),
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

if GS_BUCKET_NAME:
    GS_DEFAULT_ACL = "publicRead"     # media is public; URLs are unguessable
    GS_QUERYSTRING_AUTH = False       # stable URLs, no expiring signatures
    GS_FILE_OVERWRITE = False         # keep Django's uniquifying suffixes

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REDIS_URL = config("REDIS_URL", default="")
# Logical databases on that Redis (core/redis_urls.py): the cache's FLUSHDB must
# never reach the Channels layer's groups. Set both to 0 for a Redis that has
# only one database (e.g. Redis Cluster).
REDIS_CACHE_DB = config("REDIS_CACHE_DB", default=1, cast=int)
REDIS_CHANNELS_DB = config("REDIS_CHANNELS_DB", default=0, cast=int)
# Without timeouts an unreachable Redis hangs each request for the OS TCP
# timeout (minutes) instead of failing. Seconds.
REDIS_CONNECT_TIMEOUT = config("REDIS_CONNECT_TIMEOUT", default=0.5, cast=float)
REDIS_SOCKET_TIMEOUT = config("REDIS_SOCKET_TIMEOUT", default=1.0, cast=float)
# The channel layer's read timeout: above its 5s blocking wait for messages.
REDIS_CHANNELS_SOCKET_TIMEOUT = config("REDIS_CHANNELS_SOCKET_TIMEOUT", default=10.0, cast=float)
# PEM file of the CA that signed Redis's TLS certificate, for rediss:// URLs
# (Memorystore in-transit encryption uses its own CA). Applied to the cache,
# the channel layer and chat presence; ignored for plain redis://.
REDIS_SSL_CA_CERTS = config("REDIS_SSL_CA_CERTS", default="")

# Throttle counters and phone OTPs live in the cache, so with more than one
# worker it must be shared: Redis whenever REDIS_URL is set. LocMem (per
# process) is only for dev, tests and single-process deploys.
CACHES = {
    "default": {
        "BACKEND": config(
            "CACHE_BACKEND",
            default=(
                # Reads miss and writes skip while Redis is down (core/cache.py).
                "core.cache.TolerantRedisCache"
                if REDIS_URL
                else "django.core.cache.backends.locmem.LocMemCache"
            ),
        ),
        "LOCATION": config(
            "CACHE_LOCATION",
            default=redis_with_db(REDIS_URL, REDIS_CACHE_DB) if REDIS_URL else "ecommerce-cache",
        ),
        "KEY_PREFIX": "cache",
    }
}
REDIS_CACHE_BACKENDS = (
    "django.core.cache.backends.redis.RedisCache",
    "core.cache.TolerantRedisCache",
)
if CACHES["default"]["BACKEND"] in REDIS_CACHE_BACKENDS:
    # Passed to redis-py's connection pool. Cache calls are single round trips,
    # so a short read timeout is safe here.
    CACHES["default"]["OPTIONS"] = {
        "socket_connect_timeout": REDIS_CONNECT_TIMEOUT,
        "socket_timeout": REDIS_SOCKET_TIMEOUT,
        "retry": redis_fail_fast_retry(),
        **redis_tls_options(CACHES["default"]["LOCATION"], REDIS_SSL_CA_CERTS),
    }
# Phone verification codes (accounts/otp_store.py): same storage and keys as
# the default cache, but always the strict backend, so they fail closed.
CACHES["otp"] = dict(CACHES["default"])
if CACHES["otp"]["BACKEND"] == "core.cache.TolerantRedisCache":
    CACHES["otp"]["BACKEND"] = "django.core.cache.backends.redis.RedisCache"

ASGI_APPLICATION = "core.asgi.application"

# Channel layer limits, shared by both backends:
# - capacity: messages queued per socket before group_send *silently drops*
#   the overflow (channels-redis only logs it at INFO, surfaced below). The
#   default 100 is reachable by a staff inbox socket, which receives every
#   thread's messages, typing and presence while its tab is busy.
# - expiry: seconds an undelivered message lives.
# - group_expiry: group memberships expire after this; it must not be shorter
#   than the longest socket (daphne's websocket_timeout, default 86400s), or
#   a long-lived tab silently stops receiving its groups' messages.
CHANNEL_LAYER_LIMITS = {
    "capacity": config("CHANNEL_LAYER_CAPACITY", default=1000, cast=int),
    "expiry": 60,
    "group_expiry": 86400,
}

# Realtime fan-out: Redis when REDIS_URL is set (multi-process safe), else the
# per-process InMemory layer (dev, tests, and single-process deploys).
CHANNEL_LAYERS = {
    "default": (
        {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [{
                    "address": redis_with_db(REDIS_URL, REDIS_CHANNELS_DB),
                    # receive() blocks in BZPOPMIN for up to 5s (channels-redis
                    # brpop_timeout), so the read timeout must be comfortably
                    # longer. It has to be explicit: redis-py 8 defaults it to
                    # 5s, which would cut those blocking reads off.
                    "socket_connect_timeout": REDIS_CONNECT_TIMEOUT,
                    "socket_timeout": REDIS_CHANNELS_SOCKET_TIMEOUT,
                    **redis_tls_options(REDIS_URL, REDIS_SSL_CA_CERTS),
                }],
                **CHANNEL_LAYER_LIMITS,
            },
        }
        if REDIS_URL
        else {"BACKEND": "channels.layers.InMemoryChannelLayer", "CONFIG": CHANNEL_LAYER_LIMITS}
    )
}

# channels-redis reports dropped (over-capacity) group messages at INFO, which
# Django's default logging hides; show them.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "channels_redis": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}

# Background jobs: Celery on RabbitMQ. Without a broker URL tasks run inline
# (eager), so dev, tests and CI need no broker.
CELERY_BROKER_URL = config("CELERY_BROKER_URL", default="")
CELERY_TASK_ALWAYS_EAGER = not CELERY_BROKER_URL
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_RESULT_SERIALIZER = "json"
# Ack only after a task finishes, one message at a time: a crashed worker's
# task is redelivered instead of lost.
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULE = {
    "release-expired-orders": {
        "task": "orders.tasks.release_expired_orders",
        "schedule": 300.0,  # every 5 minutes
    },
    "retry-pending-refunds": {
        "task": "payments.tasks.retry_pending_refunds",
        "schedule": 300.0,  # every 5 minutes
    },
    "prune-stripe-events": {
        "task": "payments.tasks.prune_stripe_events",
        "schedule": 86400.0,  # daily
    },
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "accounts.authentication.RevocableJWTAuthentication",
    ),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 12,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # Applied per-view via throttle_classes. State lives in the cache: shared
    # across workers on Redis, per-process under the LocMem fallback.
    "DEFAULT_THROTTLE_RATES": {
        "review-write": "10/hour",
        "review-vote": "60/hour",
        # Unauthenticated auth endpoints — keyed per client IP by ScopedRateThrottle.
        # Both IP-keyed limits below can be raised by env for the e2e suite,
        # where every browser shares one IP. Leave them unset in production.
        "auth-login": config("THROTTLE_AUTH_LOGIN", default="10/min"),
        "auth-register": "10/hour",
        "auth-password": "10/hour",
        # Resending the verification email: each one is a real email out.
        "auth-verify-resend": "3/hour",
        "avatar-upload": "20/hour",
        # Token refresh + logout. Generous: access tokens last 2h, so a real
        # client refreshes rarely; this only stops scripted hammering.
        "auth-token": config("THROTTLE_AUTH_TOKEN", default="30/min"),
        # Phone OTP — keyed per signed-in user. Verify allows two codes' worth
        # of wrong guesses per hour.
        "auth-phone-send": "5/hour",
        "auth-phone-verify": "10/hour",
        # WebSocket tickets: one per (re)connect; reconnects back off, so this
        # only stops a client stuck in a loop.
        "ws-ticket": "60/min",
        "chat-send": "30/min",
    },
}

SPECTACULAR_SETTINGS = {
    # `check --deploy` (run in CI) also lints the API schema, so an endpoint
    # without a documented shape, or a method field without a type, fails CI.
    "ENABLE_DJANGO_DEPLOY_CHECK": True,
    "TITLE": "Commerce API",
    "DESCRIPTION": (
        "REST API for a full-stack storefront: catalog & search, cart, coupons, "
        "orders with a state machine, returns/refunds, Stripe payments (with a "
        "keyless mock mode), and notifications. JWT auth via the /api/auth/token/ "
        "endpoints — click Authorize and paste an access token."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,  # don't list the schema endpoint in itself
    "SWAGGER_UI_SETTINGS": {"persistAuthorization": True},
    "TAGS": [
        {"name": "auth", "description": "Registration, login, tokens, profile, addresses."},
        {"name": "products", "description": "Catalog, search, categories, reviews."},
        {"name": "orders", "description": "Checkout, order lifecycle, payments."},
        {"name": "coupons", "description": "Discount quoting and validation."},
        {"name": "returns", "description": "Return requests and refunds."},
    ],
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=2),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

FRONTEND_URL = config("FRONTEND_URL", default="http://localhost:3000")
EMAIL_BACKEND = config(
    "EMAIL_BACKEND",
    default="django.core.mail.backends.console.EmailBackend",
)
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="noreply@example.com")
# Staff who get operational email: a refund Stripe rejected for good
# (payments.tasks) and, with DEBUG off, Django's 500-error reports.
# Comma-separated, "Name <a@example.com>" or bare addresses. Empty = none sent.
ADMINS = [
    (name, addr) for name, addr in getaddresses(config("ADMINS", default="", cast=Csv())) if addr
]
SERVER_EMAIL = config("SERVER_EMAIL", default=DEFAULT_FROM_EMAIL)

CORS_ALLOWED_ORIGINS = config(
    "CORS_ALLOWED_ORIGINS",
    default="http://localhost:3000",
    cast=Csv(),
)
# Checkout sends Idempotency-Key on POST /orders/ so a retried request can't
# create a second order.
CORS_ALLOW_HEADERS = (*default_headers, "idempotency-key")
# The refresh-token cookie (accounts/cookies.py) crosses origins from the
# storefront to the API, so credentialed CORS must be on for allowed origins.
CORS_ALLOW_CREDENTIALS = True
AUTH_COOKIE_SECURE = config("AUTH_COOKIE_SECURE", default=not DEBUG, cast=bool)
# Lax works when the storefront and API share a site (localhost:3000 and :8000,
# or shop.example.com and api.example.com). Separate sites — two *.run.app
# hosts — need None (and Secure), which some browsers block as third-party.
AUTH_COOKIE_SAMESITE = config("AUTH_COOKIE_SAMESITE", default="Lax")
CSRF_TRUSTED_ORIGINS = config(
    "CSRF_TRUSTED_ORIGINS",
    default="http://localhost:3000",
    cast=Csv(),
)

# Shipping (used by orders.pricing)
SHIPPING_FLAT_FEE = Decimal(config("SHIPPING_FLAT_FEE", default="5.00"))
FREE_SHIPPING_THRESHOLD = Decimal(config("FREE_SHIPPING_THRESHOLD", default="50.00"))

# Sales tax as a percent applied to discounted merchandise (8.25 → 8.25%).
# Defaults to 0 (no tax line) so nothing changes until a rate is configured.
TAX_RATE = Decimal(config("TAX_RATE", default="0"))

RETURN_WINDOW_DAYS = config("RETURN_WINDOW_DAYS", default=30, cast=int)

# Pending orders reserve stock at creation; the release_expired_orders command
# cancels (restocks + releases the coupon) any left unpaid past this window.
PENDING_ORDER_TTL_MINUTES = config("PENDING_ORDER_TTL_MINUTES", default=30, cast=int)

# Stripe payments. Leave the secret key blank to run checkout in mock mode
# (the demo default — no SDK calls, no network, no keys required).
STRIPE_SECRET_KEY = config("STRIPE_SECRET_KEY", default="")
STRIPE_PUBLISHABLE_KEY = config("STRIPE_PUBLISHABLE_KEY", default="")
STRIPE_WEBHOOK_SECRET = config("STRIPE_WEBHOOK_SECRET", default="")
STRIPE_CURRENCY = config("STRIPE_CURRENCY", default="usd")
# The Stripe API version every server call uses (payments/gateway.py). Pinned
# to the version stripe-python 11.6 defaulted to, so SDK upgrades don't move
# it; change it deliberately, after reading Stripe's upgrade notes. Webhook
# payloads follow the version set on the endpoint in the Stripe dashboard,
# so keep that the same.
STRIPE_API_VERSION = config("STRIPE_API_VERSION", default="2025-02-24.acacia")
# Keyless mock payments mark orders paid without charging — explicit opt-in
# only (defaults to DEBUG). A production deploy that forgets its Stripe keys
# must refuse payment, not give goods away.
PAYMENTS_MOCK = config("PAYMENTS_MOCK", default=DEBUG, cast=bool)

# Phone verification SMS (see accounts/sms.py). "console" prints codes — dev
# only; unset outside DEBUG, so send-code returns 503 until a provider is set.
SMS_BACKEND = config("SMS_BACKEND", default="console" if DEBUG else "")
TWILIO_ACCOUNT_SID = config("TWILIO_ACCOUNT_SID", default="")
TWILIO_AUTH_TOKEN = config("TWILIO_AUTH_TOKEN", default="")
TWILIO_FROM_NUMBER = config("TWILIO_FROM_NUMBER", default="")
TWILIO_MESSAGING_SERVICE_SID = config("TWILIO_MESSAGING_SERVICE_SID", default="")

# Web Push (VAPID). Leave the keys blank to disable browser push — the in-app
# notification center and emails still work; the subscribe UI is just hidden.
# Generate a keypair with: python -m py_vapid --gen  (or the `vapid` CLI).
VAPID_PUBLIC_KEY = config("VAPID_PUBLIC_KEY", default="")
VAPID_PRIVATE_KEY = config("VAPID_PRIVATE_KEY", default="")
VAPID_ADMIN_EMAIL = config("VAPID_ADMIN_EMAIL", default="admin@example.com")

# Google Sign-In. Leave blank to disable — the Google button hides and the
# endpoint returns "not configured". This is the OAuth client ID (public).
GOOGLE_OAUTH_CLIENT_ID = config("GOOGLE_OAUTH_CLIENT_ID", default="")
