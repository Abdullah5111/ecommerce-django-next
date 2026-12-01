"""Payment gateway abstraction over Stripe.

Without ``STRIPE_SECRET_KEY`` every call degrades to a deterministic mock mode
so checkout works end-to-end keyless; ``stripe`` is imported lazily.
"""
import json
import logging
from decimal import Decimal

from django.conf import settings

logger = logging.getLogger(__name__)

MOCK_INTENT_PREFIX = "mock_pi_"

# Stripe currencies with no minor unit — amounts are charged as whole units, not
# ×100. https://stripe.com/docs/currencies#zero-decimal
ZERO_DECIMAL_CURRENCIES = frozenset({
    "bif", "clp", "djf", "gnf", "jpy", "kmf", "krw", "mga",
    "pyg", "rwf", "ugx", "vnd", "vuv", "xaf", "xof", "xpf",
})

# Three-decimal currencies: Stripe wants ×1000, and the last digit must be 0
# (amounts are charged to the nearest 10 minor units).
# https://docs.stripe.com/currencies#three-decimal
THREE_DECIMAL_CURRENCIES = frozenset({"bhd", "jod", "kwd", "omr", "tnd"})

# PaymentIntent statuses that are still open and safe to hand back to the client
# rather than creating (and orphaning) a fresh intent.
REUSABLE_INTENT_STATUSES = frozenset(
    {"requires_payment_method", "requires_confirmation", "requires_action", "processing"}
)


class PaymentsUnavailable(Exception):
    """No Stripe key and mock payments not enabled — refuse to take payment."""


def is_live() -> bool:
    """True when a real Stripe secret key is configured."""
    return bool(getattr(settings, "STRIPE_SECRET_KEY", ""))


def _require_mock_allowed():
    # Mock mode marks orders paid without charging anything, so it must be an
    # explicit opt-in (PAYMENTS_MOCK, default = DEBUG) — never merely the
    # absence of a Stripe key, which a misconfigured deploy would hit.
    if not getattr(settings, "PAYMENTS_MOCK", False):
        raise PaymentsUnavailable("Payments are not configured.")


def _stripe():
    import stripe

    stripe.api_key = settings.STRIPE_SECRET_KEY
    # Pinned, so upgrading the SDK (which ships its own default API version)
    # can't change what Stripe sends back. Moving it is a deliberate change.
    stripe.api_version = settings.STRIPE_API_VERSION
    return stripe


def _currency():
    return getattr(settings, "STRIPE_CURRENCY", "usd").lower()


def to_cents(amount) -> int:
    """Convert a decimal money amount to Stripe's integer minor unit.

    Zero-decimal currencies (JPY, KRW, …) are charged as whole units, and
    three-decimal ones (BHD, KWD, …) as thousandths rounded to the nearest 10.
    The ×100 path would bill the former 100× and the latter a tenth.
    """
    currency = _currency()
    if currency in ZERO_DECIMAL_CURRENCIES:
        return int(Decimal(amount).quantize(Decimal("1")))
    if currency in THREE_DECIMAL_CURRENCIES:
        # Round in hundredths, then scale: the result always ends in 0.
        return int((Decimal(amount) * 100).quantize(Decimal("1"))) * 10
    return int((Decimal(amount) * 100).quantize(Decimal("1")))


def from_cents(cents) -> Decimal:
    """Inverse of ``to_cents``: Stripe's integer minor unit back to a decimal amount."""
    currency = _currency()
    if currency in ZERO_DECIMAL_CURRENCIES:
        return Decimal(int(cents)).quantize(Decimal("0.01"))
    if currency in THREE_DECIMAL_CURRENCIES:
        return (Decimal(int(cents)) / 1000).quantize(Decimal("0.01"))
    return (Decimal(int(cents)) / 100).quantize(Decimal("0.01"))


def create_payment_intent(order):
    """Create a PaymentIntent for an order's grand total.

    Returns ``(client_secret, payment_intent_id, mock)``.
    """
    # A $0 order (e.g. a 100%-off coupon) has nothing to charge, and Stripe
    # rejects a zero-amount intent — settle it through the mock path regardless
    # of mode so the client's mock branch finalizes it.
    if not is_live() and to_cents(order.total) > 0:
        _require_mock_allowed()
    if not is_live() or to_cents(order.total) <= 0:
        pi_id = f"{MOCK_INTENT_PREFIX}{order.pk}"
        return f"{pi_id}_secret_mock", pi_id, True

    stripe = _stripe()
    amount = to_cents(order.total)

    # Reuse an already-open intent for this order (e.g. the client called this
    # again after a network hiccup) so we don't leave orphaned intents behind.
    existing_id = order.payment_intent_id or ""
    if existing_id and not existing_id.startswith(MOCK_INTENT_PREFIX):
        try:
            intent = stripe.PaymentIntent.retrieve(existing_id)
        except Exception:
            intent = None
        if (
            intent is not None
            and getattr(intent, "status", None) in REUSABLE_INTENT_STATUSES
            and getattr(intent, "amount", None) == amount
        ):
            return intent.client_secret, intent.id, False

    intent = stripe.PaymentIntent.create(
        amount=amount,
        currency=settings.STRIPE_CURRENCY,
        metadata={"order_id": str(order.pk)},
        automatic_payment_methods={"enabled": True},
    )
    return intent.client_secret, intent.id, False


def verify_paid(order):
    """Confirm an order's PaymentIntent actually succeeded.

    Returns ``(ok, detail)``. In mock mode payment is always considered good.
    """
    # A $0 order has nothing to charge; mock mode (when enabled) is paid by definition.
    if to_cents(order.total) <= 0:
        return True, ""
    if not is_live():
        _require_mock_allowed()
        return True, ""
    if not order.payment_intent_id:
        return False, "No payment intent for this order."
    stripe = _stripe()
    intent = stripe.PaymentIntent.retrieve(order.payment_intent_id)
    if intent.status != "succeeded":
        return False, f"Payment not completed (status: {intent.status})."
    # Confirm the intent actually charged this order's total — a succeeded status
    # alone must not mark an order paid against a mismatched (e.g. cheaper) intent.
    if intent.amount != to_cents(order.total):
        return False, "Payment amount does not match the order total."
    return True, ""


def create_refund(order, amount, *, idempotency_key) -> str:
    """Refund ``amount`` against the order's PaymentIntent. Returns a refund id.

    No-ops (returns "") for non-positive amounts. Falls back to a mock refund id
    when not live or when the order was paid via the mock path.

    ``idempotency_key`` names the business event being refunded (one per
    cancel / per return): callers run inside a DB transaction, so a rollback
    after Stripe already refunded would otherwise let a retry refund twice.
    """
    cents = to_cents(amount)
    if cents <= 0:
        return ""
    intent_id = order.payment_intent_id or ""
    if not is_live() or not intent_id or intent_id.startswith(MOCK_INTENT_PREFIX):
        return f"mock_re_{order.pk}"
    stripe = _stripe()
    refund = stripe.Refund.create(
        payment_intent=intent_id, amount=cents, idempotency_key=idempotency_key
    )
    return refund.id


def queue_refund(order, amount, *, idempotency_key):
    """Record a refund to issue once the caller's transaction commits.

    Use this from inside a transaction instead of ``create_refund``: Stripe is
    called by ``payments.tasks.issue_refund`` after commit, so a rollback can't
    leave a refund that went out but was never recorded. Returns the pending
    ``Refund``, or None for a non-positive amount.
    """
    from django.db import transaction

    from .models import Refund

    if to_cents(amount) <= 0:
        return None
    refund = Refund.objects.create(
        order=order, amount=amount, idempotency_key=idempotency_key
    )
    transaction.on_commit(lambda: _enqueue_refund(refund.pk))
    return refund


def _enqueue_refund(refund_id):
    from .tasks import issue_refund

    try:
        issue_refund.delay(refund_id)
    except Exception:
        # Broker down: leave it to retry_pending_refunds rather than calling
        # Stripe inline from the request that just committed.
        logger.exception("Could not queue refund %s; the retry sweep will pick it up", refund_id)


def cancel_intent(intent_id) -> None:
    """Best-effort: cancel an open PaymentIntent so it can no longer be paid.

    Called when an unpaid order is cancelled. If the intent already succeeded
    (or can't be cancelled) the webhook's stray-payment refund is the backstop.
    """
    if not is_live() or not intent_id or intent_id.startswith(MOCK_INTENT_PREFIX):
        return
    try:
        _stripe().PaymentIntent.cancel(intent_id)
    except Exception:
        logger.exception("Could not cancel PaymentIntent %s", intent_id)


def refund_intent(intent_id, cents, idempotency_key) -> str:
    """Refund a specific PaymentIntent (not necessarily the order's recorded
    one). The idempotency key makes Stripe webhook redeliveries safe."""
    refund = _stripe().Refund.create(
        payment_intent=intent_id, amount=cents, idempotency_key=idempotency_key
    )
    return refund.id


class PaymentMethodNotFound(Exception):
    """No such card, or it belongs to another customer."""


def _require_live():
    # Saved cards live in Stripe; mock mode has nowhere to keep them.
    if not is_live():
        raise PaymentsUnavailable("Saved cards need Stripe to be configured.")


def get_or_create_customer(user) -> str:
    """The user's Stripe Customer id, creating the Customer on first use.

    The user row is locked so concurrent first requests can't each create one,
    and the idempotency key covers a crash between Stripe and the save.
    """
    from django.contrib.auth import get_user_model
    from django.db import transaction

    _require_live()
    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=user.pk)
        if locked.stripe_customer_id:
            return locked.stripe_customer_id
        customer = _stripe().Customer.create(
            email=locked.email,
            name=locked.get_full_name() or locked.username,
            metadata={"user_id": str(locked.pk)},
            idempotency_key=f"customer-{locked.pk}",
        )
        locked.stripe_customer_id = customer.id
        locked.save(update_fields=["stripe_customer_id"])
    user.stripe_customer_id = customer.id
    return customer.id


def create_setup_intent(user) -> str:
    """Start saving a card for ``user``; returns the SetupIntent client secret."""
    customer_id = get_or_create_customer(user)
    intent = _stripe().SetupIntent.create(
        customer=customer_id,
        payment_method_types=["card"],
        usage="off_session",
    )
    return intent.client_secret


def list_cards(user) -> list[dict]:
    """The user's saved cards, newest first. Empty if they never saved one."""
    _require_live()
    if not user.stripe_customer_id:
        return []
    methods = _stripe().PaymentMethod.list(customer=user.stripe_customer_id, type="card")
    return [
        {
            "id": pm.id,
            "brand": pm.card.brand,
            "last4": pm.card.last4,
            "exp_month": pm.card.exp_month,
            "exp_year": pm.card.exp_year,
        }
        for pm in methods.data
    ]


def detach_card(user, payment_method_id) -> None:
    """Remove a saved card — only one attached to this user's Customer."""
    _require_live()
    stripe = _stripe()
    try:
        pm = stripe.PaymentMethod.retrieve(payment_method_id)
    # Top-level name: the stripe.error module was removed in stripe-python 13.
    except stripe.InvalidRequestError as exc:
        raise PaymentMethodNotFound() from exc
    # A card id is not a secret; never detach one from someone else's account.
    if not user.stripe_customer_id or pm.customer != user.stripe_customer_id:
        raise PaymentMethodNotFound()
    stripe.PaymentMethod.detach(payment_method_id)


def construct_event(payload: bytes, sig_header: str):
    """Verify a Stripe webhook signature and return the parsed event.

    Raises ``ValueError`` on a bad payload or signature.

    Returns plain dicts, not Stripe objects: the handlers read events with
    ``event["..."]`` and ``.get()``, and since stripe-python 15 StripeObject is
    no longer a dict. So verify the signature with the SDK, then parse the
    JSON ourselves (what ``Webhook.construct_event`` does internally).
    """
    stripe = _stripe()
    text = payload.decode("utf-8") if isinstance(payload, bytes) else payload
    try:
        stripe.WebhookSignature.verify_header(
            text, sig_header, settings.STRIPE_WEBHOOK_SECRET,
            tolerance=stripe.Webhook.DEFAULT_TOLERANCE,
        )
        return json.loads(text)
    except Exception as exc:  # invalid payload or signature
        raise ValueError(str(exc)) from exc
