import types
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APITestCase

from orders.models import Order
from payments import gateway
from products.models import Category, Product

User = get_user_model()

LIVE = dict(
    STRIPE_SECRET_KEY="sk_test_x",
    STRIPE_PUBLISHABLE_KEY="pk_test_x",
    STRIPE_WEBHOOK_SECRET="whsec_x",
)


def _fake_stripe(intent_id="pi_live_1", secret="pi_live_1_secret", status="succeeded", amount=0):
    s = MagicMock()
    s.PaymentIntent.create.return_value = types.SimpleNamespace(id=intent_id, client_secret=secret)
    s.PaymentIntent.retrieve.return_value = types.SimpleNamespace(
        id=intent_id, status=status, amount=amount
    )
    s.Refund.create.return_value = types.SimpleNamespace(id="re_live_1")
    return s


class GatewayUnitTests(TestCase):
    def test_to_cents_rounds_to_minor_units(self):
        self.assertEqual(gateway.to_cents(Decimal("40.00")), 4000)
        self.assertEqual(gateway.to_cents(Decimal("19.99")), 1999)

    @override_settings(STRIPE_CURRENCY="jpy")
    def test_to_cents_uses_whole_units_for_zero_decimal_currency(self):
        # ¥8000 must bill as 8000, not 800000.
        self.assertEqual(gateway.to_cents(Decimal("8000.00")), 8000)

    @override_settings(STRIPE_CURRENCY="kwd")
    def test_to_cents_uses_thousandths_for_three_decimal_currency(self):
        # 12.50 KWD is 12500 fils; the old ×100 path billed 1250 (a tenth).
        self.assertEqual(gateway.to_cents(Decimal("12.50")), 12500)
        # Stripe requires the last digit to be 0.
        self.assertEqual(gateway.to_cents(Decimal("0.07")) % 10, 0)

    def test_from_cents_round_trips_in_every_currency_class(self):
        for currency, amount in (("usd", "19.99"), ("jpy", "8000.00"), ("bhd", "7.35")):
            with self.subTest(currency=currency), override_settings(STRIPE_CURRENCY=currency):
                self.assertEqual(
                    gateway.from_cents(gateway.to_cents(Decimal(amount))), Decimal(amount)
                )

    def test_mock_mode_is_not_live_by_default(self):
        self.assertFalse(gateway.is_live())

    def test_create_refund_noop_for_non_positive(self):
        order = types.SimpleNamespace(pk=1, payment_intent_id="")
        self.assertEqual(gateway.create_refund(order, Decimal("0"), idempotency_key="k"), "")


class FreeOrderPaymentTests(TestCase):
    """A $0 order must settle without a Stripe intent even in live mode."""

    @override_settings(**LIVE)
    def test_zero_total_uses_mock_intent_even_when_live(self):
        order = types.SimpleNamespace(pk=7, total=Decimal("0.00"), payment_intent_id="")
        _secret, intent_id, mock = gateway.create_payment_intent(order)
        self.assertTrue(mock)
        self.assertTrue(intent_id.startswith(gateway.MOCK_INTENT_PREFIX))

    @override_settings(**LIVE)
    def test_zero_total_verifies_as_paid(self):
        order = types.SimpleNamespace(pk=7, total=Decimal("0.00"), payment_intent_id="")
        ok, _detail = gateway.verify_paid(order)
        self.assertTrue(ok)

    def test_create_refund_mock_id_without_keys(self):
        order = types.SimpleNamespace(pk=7, payment_intent_id="mock_pi_7")
        self.assertEqual(gateway.create_refund(order, Decimal("5"), idempotency_key="k"), "mock_re_7")

    @override_settings(**LIVE)
    def test_create_refund_calls_stripe_when_live(self):
        order = types.SimpleNamespace(pk=9, payment_intent_id="pi_live_1")
        with patch.object(gateway, "_stripe", return_value=_fake_stripe()) as m:
            rid = gateway.create_refund(order, Decimal("12.50"), idempotency_key="cancel-9")
        self.assertEqual(rid, "re_live_1")
        m.return_value.Refund.create.assert_called_once_with(
            payment_intent="pi_live_1", amount=1250, idempotency_key="cancel-9"
        )


class PaymentIntentApiTests(APITestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Gear")
        self.p = Product.objects.create(
            name="Widget", price=Decimal("40.00"), stock=10, category=self.cat
        )
        self.user = User.objects.create_user(
            username="buyer", email="buyer@example.com", password="pw-123456"
        )
        self.client.force_authenticate(self.user)

    def _order(self):
        body = {"shipping_address": "123 Test St", "items": [{"product": self.p.id, "quantity": 2}]}
        res = self.client.post("/api/orders/", body, format="json")
        self.assertEqual(res.status_code, 201)
        return Order.objects.get(id=res.data["id"])

    def test_mock_intent_returns_stub_and_stores_id(self):
        order = self._order()
        res = self.client.post(f"/api/orders/{order.id}/create-payment-intent/")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["mock"])
        self.assertTrue(res.data["client_secret"])
        order.refresh_from_db()
        self.assertEqual(order.payment_intent_id, f"mock_pi_{order.id}")

    def test_intent_rejected_for_non_pending_order(self):
        order = self._order()
        self.client.post(f"/api/orders/{order.id}/pay/")  # -> PAID
        res = self.client.post(f"/api/orders/{order.id}/create-payment-intent/")
        self.assertEqual(res.status_code, 400)

    def test_mock_pay_marks_order_paid(self):
        order = self._order()
        res = self.client.post(f"/api/orders/{order.id}/pay/")
        self.assertEqual(res.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)

    @override_settings(**LIVE)
    def test_live_intent_uses_stripe_and_exposes_publishable_key(self):
        order = self._order()
        with patch.object(gateway, "_stripe", return_value=_fake_stripe()):
            res = self.client.post(f"/api/orders/{order.id}/create-payment-intent/")
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data["mock"])
        self.assertEqual(res.data["publishable_key"], "pk_test_x")
        order.refresh_from_db()
        self.assertEqual(order.payment_intent_id, "pi_live_1")

    @override_settings(**LIVE)
    def test_reuses_existing_open_intent(self):
        order = self._order()
        order.payment_intent_id = "pi_live_existing"
        order.save(update_fields=["payment_intent_id"])
        reusable = types.SimpleNamespace(
            id="pi_live_existing",
            client_secret="sec_existing",
            status="requires_payment_method",
            amount=gateway.to_cents(order.total),
        )
        fake = MagicMock()
        fake.PaymentIntent.retrieve.return_value = reusable
        with patch.object(gateway, "_stripe", return_value=fake):
            res = self.client.post(f"/api/orders/{order.id}/create-payment-intent/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["client_secret"], "sec_existing")
        fake.PaymentIntent.create.assert_not_called()
        order.refresh_from_db()
        self.assertEqual(order.payment_intent_id, "pi_live_existing")

    @override_settings(**LIVE)
    def test_live_pay_rejected_when_intent_not_succeeded(self):
        order = self._order()
        order.payment_intent_id = "pi_live_1"
        order.save(update_fields=["payment_intent_id"])
        with patch.object(gateway, "_stripe", return_value=_fake_stripe(status="requires_payment_method")):
            res = self.client.post(f"/api/orders/{order.id}/pay/")
        self.assertEqual(res.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)

    @override_settings(**LIVE)
    def test_live_pay_succeeds_when_intent_succeeded(self):
        order = self._order()
        order.payment_intent_id = "pi_live_1"
        order.save(update_fields=["payment_intent_id"])
        fake = _fake_stripe(status="succeeded", amount=gateway.to_cents(order.total))
        with patch.object(gateway, "_stripe", return_value=fake):
            res = self.client.post(f"/api/orders/{order.id}/pay/")
        self.assertEqual(res.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)

    @override_settings(**LIVE)
    def test_live_pay_rejected_when_intent_amount_mismatches(self):
        order = self._order()
        order.payment_intent_id = "pi_live_1"
        order.save(update_fields=["payment_intent_id"])
        # Succeeded, but for one cent less than the order total.
        fake = _fake_stripe(status="succeeded", amount=gateway.to_cents(order.total) - 1)
        with patch.object(gateway, "_stripe", return_value=fake):
            res = self.client.post(f"/api/orders/{order.id}/pay/")
        self.assertEqual(res.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)


class WebhookTests(APITestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Gear")
        self.p = Product.objects.create(
            name="Widget", price=Decimal("40.00"), stock=10, category=self.cat
        )
        self.user = User.objects.create_user(
            username="buyer", email="buyer@example.com", password="pw-123456"
        )

    def _pending_order(self):
        order = Order.objects.create(
            user=self.user, shipping_address="123 Test St", total=Decimal("80.00")
        )
        return order

    def _post(self, body=b"{}"):
        return self.client.post(
            "/api/payments/webhook/", data=body, content_type="application/json"
        )

    def test_payment_succeeded_marks_order_paid(self):
        order = self._pending_order()
        event = {
            "type": "payment_intent.succeeded",
            "data": {"object": {
                "id": "pi_x",
                "amount": gateway.to_cents(order.total),
                "metadata": {"order_id": str(order.id)},
            }},
        }
        with patch.object(gateway, "construct_event", return_value=event):
            res = self._post()
        self.assertEqual(res.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)

    def test_stores_intent_id_when_resolved_by_metadata(self):
        order = self._pending_order()  # no payment_intent_id yet
        event = {
            "type": "payment_intent.succeeded",
            "data": {"object": {
                "id": "pi_hosted",
                "amount": gateway.to_cents(order.total),
                "metadata": {"order_id": str(order.id)},
            }},
        }
        with patch.object(gateway, "construct_event", return_value=event):
            self._post()
        order.refresh_from_db()
        # Stored so a later refund can reach the real Stripe intent.
        self.assertEqual(order.payment_intent_id, "pi_hosted")

    def test_amount_mismatch_does_not_mark_paid(self):
        order = self._pending_order()
        event = {
            "type": "payment_intent.succeeded",
            "data": {"object": {
                "id": "pi_x",
                "amount": gateway.to_cents(order.total) - 100,  # underpaid
                "metadata": {"order_id": str(order.id)},
            }},
        }
        with patch.object(gateway, "construct_event", return_value=event):
            res = self._post()
        self.assertEqual(res.status_code, 200)  # ack the event, but do not confirm
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)

    def test_resolves_order_by_intent_id_when_metadata_missing(self):
        order = self._pending_order()
        order.payment_intent_id = "pi_match"
        order.save(update_fields=["payment_intent_id"])
        event = {
            "type": "payment_intent.succeeded",
            "data": {"object": {
                "id": "pi_match", "amount": gateway.to_cents(order.total), "metadata": {},
            }},
        }
        with patch.object(gateway, "construct_event", return_value=event):
            self._post()
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)

    def test_invalid_signature_returns_400(self):
        with patch.object(gateway, "construct_event", side_effect=ValueError("bad sig")):
            res = self._post()
        self.assertEqual(res.status_code, 400)

    def test_unhandled_event_type_is_ignored(self):
        order = self._pending_order()
        event = {"type": "customer.created", "data": {"object": {}}}
        with patch.object(gateway, "construct_event", return_value=event):
            res = self._post()
        self.assertEqual(res.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)


@override_settings(PAYMENTS_MOCK=False, STRIPE_SECRET_KEY="")
class MockIsolationTests(APITestCase):
    """No Stripe key and mock not enabled (a misconfigured production deploy):
    payment must be refused, never faked."""

    def setUp(self):
        self.cat = Category.objects.create(name="Gear")
        self.p = Product.objects.create(
            name="Widget", price=Decimal("40.00"), stock=10, category=self.cat
        )
        self.user = User.objects.create_user(
            username="isolated", email="isolated@example.com", password="pw-123456"
        )
        self.client.force_authenticate(self.user)

    def _order(self):
        body = {"shipping_address": "123 Test St", "items": [{"product": self.p.id, "quantity": 1}]}
        res = self.client.post("/api/orders/", body, format="json")
        self.assertEqual(res.status_code, 201)
        return Order.objects.get(id=res.data["id"])

    def test_pay_is_refused_and_order_stays_pending(self):
        order = self._order()
        res = self.client.post(f"/api/orders/{order.id}/pay/")
        self.assertEqual(res.status_code, 503)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)

    def test_payment_intent_is_refused(self):
        order = self._order()
        res = self.client.post(f"/api/orders/{order.id}/create-payment-intent/")
        self.assertEqual(res.status_code, 503)

    def test_zero_total_order_still_settles(self):
        """Nothing to charge (e.g. a 100%-off coupon) — no payment provider needed."""
        order = self._order()
        Order.objects.filter(pk=order.pk).update(total=Decimal("0.00"))
        res = self.client.post(f"/api/orders/{order.id}/pay/")
        self.assertEqual(res.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)


@override_settings(**LIVE)
class StrayPaymentTests(APITestCase):
    """A succeeded intent that didn't pay the order must be refunded."""

    def setUp(self):
        self.cat = Category.objects.create(name="Gear")
        self.p = Product.objects.create(
            name="Widget", price=Decimal("40.00"), stock=10, category=self.cat
        )
        self.user = User.objects.create_user(
            username="stray", email="stray@example.com", password="pw-123456"
        )

    def _order(self, **kwargs):
        return Order.objects.create(
            user=self.user, shipping_address="123 Test St", total=Decimal("80.00"), **kwargs
        )

    def _succeeded(self, order, intent_id):
        event = {
            "type": "payment_intent.succeeded",
            "data": {"object": {
                "id": intent_id,
                "amount": gateway.to_cents(order.total),
                "metadata": {"order_id": str(order.id)},
            }},
        }
        fake = _fake_stripe()
        with patch.object(gateway, "construct_event", return_value=event), \
                patch.object(gateway, "_stripe", return_value=fake):
            res = self.client.post(
                "/api/payments/webhook/", data=b"{}", content_type="application/json"
            )
        self.assertEqual(res.status_code, 200)
        return fake

    def test_payment_for_cancelled_order_is_refunded(self):
        order = self._order(status=Order.Status.CANCELLED, payment_intent_id="pi_late")
        fake = self._succeeded(order, "pi_late")
        fake.Refund.create.assert_called_once_with(
            payment_intent="pi_late", amount=8000, idempotency_key="stray-pi_late"
        )
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)

    def test_second_intent_on_paid_order_is_refunded(self):
        from django.utils import timezone

        order = self._order(
            status=Order.Status.PAID, paid_at=timezone.now(), payment_intent_id="pi_first"
        )
        fake = self._succeeded(order, "pi_stale_tab")
        fake.Refund.create.assert_called_once_with(
            payment_intent="pi_stale_tab", amount=8000, idempotency_key="stray-pi_stale_tab"
        )

    def test_redelivered_event_for_the_paying_intent_is_a_noop(self):
        from django.utils import timezone

        order = self._order(
            status=Order.Status.PAID, paid_at=timezone.now(), payment_intent_id="pi_paid"
        )
        fake = self._succeeded(order, "pi_paid")
        fake.Refund.create.assert_not_called()

    def test_cancelling_unpaid_order_cancels_its_open_intent(self):
        from orders import transitions

        order = self._order(payment_intent_id="pi_open")
        fake = _fake_stripe()
        with patch.object(gateway, "_stripe", return_value=fake), \
                self.captureOnCommitCallbacks(execute=True):
            transitions.cancel(order)
        fake.PaymentIntent.cancel.assert_called_once_with("pi_open")


@override_settings(**LIVE)
class RefundIdempotencyTests(APITestCase):
    """Every Stripe refund carries a key naming the event it refunds, so a
    retry after a rolled-back transaction can't refund twice."""

    def setUp(self):
        self.cat = Category.objects.create(name="Gear")
        self.p = Product.objects.create(
            name="Widget", price=Decimal("40.00"), stock=10, category=self.cat
        )
        self.user = User.objects.create_user(
            username="idem", email="idem@example.com", password="pw-123456"
        )

    def test_cancelling_paid_order_refunds_with_cancel_key(self):
        from django.utils import timezone

        from orders import transitions

        order = Order.objects.create(
            user=self.user, shipping_address="123 Test St", total=Decimal("80.00"),
            status=Order.Status.PAID, paid_at=timezone.now(), payment_intent_id="pi_live_1",
        )
        fake = _fake_stripe()
        with patch.object(gateway, "_stripe", return_value=fake), \
                self.captureOnCommitCallbacks(execute=True):
            transitions.cancel(order)
        fake.Refund.create.assert_called_once_with(
            payment_intent="pi_live_1", amount=8000, idempotency_key=f"cancel-{order.pk}"
        )


@override_settings(**LIVE)
class RefundOutboxTests(APITestCase):
    """Refunds are recorded in the cancel/return transaction and sent to Stripe
    only after it commits — never the other way round."""

    def setUp(self):
        from django.utils import timezone

        user = User.objects.create_user(
            username="outbox", email="outbox@example.com", password="pw-123456"
        )
        self.order = Order.objects.create(
            user=user, shipping_address="123 Test St", total=Decimal("80.00"),
            status=Order.Status.PAID, paid_at=timezone.now(), payment_intent_id="pi_live_1",
        )

    def test_no_stripe_call_until_commit(self):
        from orders import transitions
        from payments.models import Refund

        fake = _fake_stripe()
        with patch.object(gateway, "_stripe", return_value=fake), \
                self.captureOnCommitCallbacks(execute=False) as callbacks:
            transitions.cancel(self.order)
            fake.Refund.create.assert_not_called()  # still inside the transaction
        refund = Refund.objects.get()
        self.assertEqual(refund.status, Refund.Status.PENDING)
        self.assertEqual(refund.amount, Decimal("80.00"))
        with patch.object(gateway, "_stripe", return_value=fake):
            for cb in callbacks:
                cb()
        fake.Refund.create.assert_called_once()
        refund.refresh_from_db()
        self.assertEqual(refund.status, Refund.Status.SUCCEEDED)
        self.assertEqual(refund.stripe_refund_id, "re_live_1")
        self.assertTrue(self.order.events.filter(message__contains="re_live_1").exists())

    def test_rolled_back_cancel_leaves_no_refund(self):
        from django.db import transaction

        from orders import transitions
        from payments.models import Refund

        fake = _fake_stripe()
        with patch.object(gateway, "_stripe", return_value=fake):
            try:
                with transaction.atomic():
                    transitions.cancel(self.order)
                    raise RuntimeError("something later in the request failed")
            except RuntimeError:
                pass
        fake.Refund.create.assert_not_called()
        self.assertFalse(Refund.objects.exists())
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PAID)

    def _pending(self, **kwargs):
        from payments.models import Refund

        return Refund.objects.create(
            order=self.order, amount=Decimal("80.00"), idempotency_key="cancel-x", **kwargs
        )

    def test_failed_call_stays_pending_then_fails_after_max_attempts(self):
        from payments.models import Refund
        from payments.tasks import REFUND_MAX_ATTEMPTS, issue_refund

        refund = self._pending()
        failing = _fake_stripe()
        failing.Refund.create.side_effect = RuntimeError("Stripe is down")
        with patch.object(gateway, "_stripe", return_value=failing):
            issue_refund(refund.pk)
            refund.refresh_from_db()
            self.assertEqual(refund.status, Refund.Status.PENDING)
            self.assertEqual(refund.attempts, 1)
            self.assertEqual(refund.last_error, "Stripe is down")
            for _ in range(REFUND_MAX_ATTEMPTS - 1):
                issue_refund(refund.pk)
        refund.refresh_from_db()
        self.assertEqual(refund.status, Refund.Status.FAILED)
        self.assertTrue(
            self.order.events.filter(message__contains="needs staff attention").exists()
        )

    @override_settings(ADMINS=[("Ops", "ops@example.com")])
    def test_permanent_failure_emails_admins_once(self):
        from django.core import mail

        from payments.tasks import REFUND_MAX_ATTEMPTS, issue_refund

        refund = self._pending()
        failing = _fake_stripe()
        failing.Refund.create.side_effect = RuntimeError("card_declined")
        with patch.object(gateway, "_stripe", return_value=failing):
            for _ in range(REFUND_MAX_ATTEMPTS - 1):
                with self.captureOnCommitCallbacks(execute=True):
                    issue_refund(refund.pk)
            self.assertEqual(len(mail.outbox), 0)  # still retrying: no alert yet
            with self.captureOnCommitCallbacks(execute=True):
                issue_refund(refund.pk)
            with self.captureOnCommitCallbacks(execute=True):
                issue_refund(refund.pk)  # already failed: skipped, no second email
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, ["ops@example.com"])
        self.assertIn(f"order #{self.order.pk}", msg.subject)
        self.assertIn("card_declined", msg.body)

    @override_settings(ADMINS=[])
    def test_permanent_failure_without_admins_sends_nothing(self):
        from django.core import mail

        from payments.models import Refund
        from payments.tasks import REFUND_MAX_ATTEMPTS, issue_refund

        refund = self._pending()
        failing = _fake_stripe()
        failing.Refund.create.side_effect = RuntimeError("Stripe is down")
        with patch.object(gateway, "_stripe", return_value=failing):
            for _ in range(REFUND_MAX_ATTEMPTS):
                with self.captureOnCommitCallbacks(execute=True):
                    issue_refund(refund.pk)
        refund.refresh_from_db()
        self.assertEqual(refund.status, Refund.Status.FAILED)
        self.assertEqual(len(mail.outbox), 0)

    def test_issued_refund_is_not_sent_again(self):
        from payments.models import Refund
        from payments.tasks import issue_refund

        refund = self._pending(status=Refund.Status.SUCCEEDED, stripe_refund_id="re_done")
        fake = _fake_stripe()
        with patch.object(gateway, "_stripe", return_value=fake):
            issue_refund(refund.pk)
        fake.Refund.create.assert_not_called()

    def test_sweep_requeues_only_stale_pending_refunds(self):
        from django.utils import timezone

        from payments.models import Refund
        from payments.tasks import REFUND_STALE_AFTER, retry_pending_refunds

        stale = self._pending()
        Refund.objects.filter(pk=stale.pk).update(
            updated_at=timezone.now() - REFUND_STALE_AFTER * 2
        )
        Refund.objects.create(  # just queued — its own task is still on the way
            order=self.order, amount=Decimal("5.00"), idempotency_key="return-1"
        )
        fake = _fake_stripe()
        with patch.object(gateway, "_stripe", return_value=fake):
            self.assertEqual(retry_pending_refunds(), 1)
        fake.Refund.create.assert_called_once_with(
            payment_intent="pi_live_1", amount=8000, idempotency_key="cancel-x"
        )


class DashboardRefundTests(APITestCase):
    """``charge.refunded`` mirrors refunds made outside the store onto the order."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="dash", email="dash@example.com", password="pw-123456"
        )

    def _order(self, **kwargs):
        from django.utils import timezone

        fields = dict(
            user=self.user, shipping_address="123 Test St", total=Decimal("80.00"),
            subtotal=Decimal("80.00"), status=Order.Status.PAID, paid_at=timezone.now(),
            payment_intent_id="pi_paid",
        )
        fields.update(kwargs)
        return Order.objects.create(**fields)

    def _refunded(self, amount_refunded, intent_id="pi_paid"):
        event = {
            "type": "charge.refunded",
            "data": {"object": {
                "id": "ch_1", "payment_intent": intent_id, "amount_refunded": amount_refunded,
            }},
        }
        with patch.object(gateway, "construct_event", return_value=event), \
                self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(
                "/api/payments/webhook/", data=b"{}", content_type="application/json"
            )
        self.assertEqual(res.status_code, 200)

    def test_full_dashboard_refund_marks_order_refunded(self):
        order = self._order()
        self._refunded(8000)
        order.refresh_from_db()
        self.assertEqual(order.refunded_total, Decimal("80.00"))
        self.assertEqual(order.status, Order.Status.REFUNDED)
        self.assertTrue(order.events.filter(message="Refunded $80.00 in Stripe").exists())

    def test_partial_refund_on_paid_order_keeps_it_shippable(self):
        order = self._order()
        self._refunded(1500)
        order.refresh_from_db()
        self.assertEqual(order.refunded_total, Decimal("15.00"))
        self.assertEqual(order.status, Order.Status.PAID)

    def test_partial_refund_on_delivered_order_is_partially_refunded(self):
        order = self._order(status=Order.Status.DELIVERED)
        self._refunded(1500)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PARTIALLY_REFUNDED)

    def test_only_the_new_part_of_a_running_total_is_recorded(self):
        order = self._order(status=Order.Status.DELIVERED)
        self._refunded(1500)
        self._refunded(4000)  # Stripe sends the charge's cumulative total
        order.refresh_from_db()
        self.assertEqual(order.refunded_total, Decimal("40.00"))
        self.assertTrue(order.events.filter(message="Refunded $25.00 in Stripe").exists())

    def test_redelivered_event_is_a_noop(self):
        order = self._order()
        self._refunded(1500)
        self._refunded(1500)
        order.refresh_from_db()
        self.assertEqual(order.refunded_total, Decimal("15.00"))
        self.assertEqual(order.events.filter(message__contains="in Stripe").count(), 1)

    def test_store_issued_refund_is_not_counted_twice(self):
        # A cancel already recorded the full refund; Stripe's event echoes it.
        order = self._order(status=Order.Status.CANCELLED, refunded_total=Decimal("80.00"))
        self._refunded(8000)
        order.refresh_from_db()
        self.assertEqual(order.refunded_total, Decimal("80.00"))
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertFalse(order.events.filter(message__contains="in Stripe").exists())

    def test_refund_of_another_intent_is_ignored(self):
        # A stray-payment refund is for a different intent than the order's.
        order = self._order()
        self._refunded(8000, intent_id="pi_stray")
        order.refresh_from_db()
        self.assertEqual(order.refunded_total, Decimal("0"))
        self.assertEqual(order.status, Order.Status.PAID)

    def test_unpaid_order_is_ignored(self):
        order = self._order(status=Order.Status.PENDING, paid_at=None)
        self._refunded(8000)
        order.refresh_from_db()
        self.assertEqual(order.refunded_total, Decimal("0"))

    def test_customer_is_notified(self):
        from notifications.models import Notification

        self._order()
        self._refunded(8000)
        self.assertTrue(
            Notification.objects.filter(
                user=self.user, kind=Notification.Kind.ORDER_REFUNDED
            ).exists()
        )


class DisputeTests(APITestCase):
    """Chargebacks land on the order's timeline."""

    def setUp(self):
        from django.utils import timezone

        user = User.objects.create_user(
            username="disp", email="disp@example.com", password="pw-123456"
        )
        self.order = Order.objects.create(
            user=user, shipping_address="123 Test St", total=Decimal("80.00"),
            status=Order.Status.DELIVERED, paid_at=timezone.now(), payment_intent_id="pi_paid",
        )

    def _dispute(self, event_type, **fields):
        dispute = {"id": "dp_1", "payment_intent": "pi_paid", "amount": 8000}
        dispute.update(fields)
        event = {"type": event_type, "data": {"object": dispute}}
        with patch.object(gateway, "construct_event", return_value=event):
            res = self.client.post(
                "/api/payments/webhook/", data=b"{}", content_type="application/json"
            )
        self.assertEqual(res.status_code, 200)

    def test_opened_dispute_is_logged_once(self):
        self._dispute("charge.dispute.created", reason="product_not_received")
        self._dispute("charge.dispute.created", reason="product_not_received")
        events = self.order.events.filter(message__startswith="Payment disputed")
        self.assertEqual(events.count(), 1)
        self.assertEqual(
            events.get().message, "Payment disputed: $80.00 (product not received) [dp_1]"
        )

    def test_closed_dispute_logs_outcome_and_leaves_refunds_alone(self):
        self._dispute("charge.dispute.closed", status="lost")
        self.assertTrue(
            self.order.events.filter(message="Dispute lost: $80.00 [dp_1]").exists()
        )
        self.order.refresh_from_db()
        self.assertEqual(self.order.refunded_total, Decimal("0"))
        self.assertEqual(self.order.status, Order.Status.DELIVERED)


@override_settings(**LIVE)
class EventDedupeTests(APITestCase):
    """Each Stripe event id is handled once, however often it's delivered."""

    def setUp(self):
        user = User.objects.create_user(
            username="dedupe", email="dedupe@example.com", password="pw-123456"
        )
        # A late payment for a cancelled order triggers a Stripe refund call —
        # an observable side effect a redelivery must not repeat.
        self.order = Order.objects.create(
            user=user, shipping_address="123 Test St", total=Decimal("80.00"),
            status=Order.Status.CANCELLED, payment_intent_id="pi_late",
        )
        self.event = {
            "id": "evt_1",
            "type": "payment_intent.succeeded",
            "data": {"object": {
                "id": "pi_late", "amount": 8000,
                "metadata": {"order_id": str(self.order.id)},
            }},
        }

    def _deliver(self, fake):
        with patch.object(gateway, "construct_event", return_value=self.event), \
                patch.object(gateway, "_stripe", return_value=fake):
            return self.client.post(
                "/api/payments/webhook/", data=b"{}", content_type="application/json"
            )

    def test_redelivered_event_is_handled_once(self):
        from payments.models import StripeEvent

        fake = _fake_stripe()
        self.assertEqual(self._deliver(fake).status_code, 200)
        self.assertEqual(self._deliver(fake).status_code, 200)
        fake.Refund.create.assert_called_once()
        self.assertEqual(StripeEvent.objects.filter(event_id="evt_1").count(), 1)

    def test_failed_handler_is_not_recorded_so_the_retry_runs(self):
        from payments.models import StripeEvent

        failing = _fake_stripe()
        failing.Refund.create.side_effect = RuntimeError("Stripe is down")
        self.client.raise_request_exception = False
        self.assertEqual(self._deliver(failing).status_code, 500)
        self.assertFalse(StripeEvent.objects.exists())

        fake = _fake_stripe()
        self.assertEqual(self._deliver(fake).status_code, 200)
        fake.Refund.create.assert_called_once()

    def test_prune_drops_only_old_events(self):
        from datetime import timedelta

        from django.utils import timezone

        from payments.models import StripeEvent
        from payments.tasks import prune_stripe_events

        old = StripeEvent.objects.create(event_id="evt_old", type="x")
        StripeEvent.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=31)
        )
        StripeEvent.objects.create(event_id="evt_new", type="x")
        self.assertEqual(prune_stripe_events(), 1)
        self.assertEqual(
            list(StripeEvent.objects.values_list("event_id", flat=True)), ["evt_new"]
        )


class PaymentsCommandTests(APITestCase):
    """Management-command wrappers for the Beat tasks, run by scheduled jobs
    where there is no Celery Beat (Cloud Run)."""

    def test_prune_command_reports_deleted_rows(self):
        from datetime import timedelta
        from io import StringIO

        from django.core.management import call_command
        from django.utils import timezone

        from payments.models import StripeEvent

        old = StripeEvent.objects.create(event_id="evt_old", type="x")
        StripeEvent.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=40)
        )
        out = StringIO()
        call_command("prune_stripe_events", stdout=out)
        self.assertIn("Deleted 1", out.getvalue())
        self.assertFalse(StripeEvent.objects.exists())

    def test_retry_command_reports_requeued_refunds(self):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("retry_pending_refunds", stdout=out)
        self.assertIn("Re-queued 0", out.getvalue())


def _card(pm_id, customer, last4="4242"):
    return types.SimpleNamespace(
        id=pm_id, customer=customer,
        card=types.SimpleNamespace(brand="visa", last4=last4, exp_month=12, exp_year=2030),
    )


class _StripeInvalidRequest(Exception):
    pass


def _cards_stripe(cards=(), retrieve=None):
    s = MagicMock()
    s.InvalidRequestError = _StripeInvalidRequest
    s.Customer.create.return_value = types.SimpleNamespace(id="cus_new")
    s.SetupIntent.create.return_value = types.SimpleNamespace(client_secret="seti_secret")
    s.PaymentMethod.list.return_value = types.SimpleNamespace(data=list(cards))
    if retrieve is not None:
        s.PaymentMethod.retrieve.side_effect = retrieve
    return s


@override_settings(**LIVE)
class SavedCardTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="cards", email="cards@example.com", password="pw-123456"
        )
        self.client.force_authenticate(self.user)

    def _has_customer(self):
        self.user.stripe_customer_id = "cus_1"
        self.user.save(update_fields=["stripe_customer_id"])

    def test_requires_sign_in(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/payments/methods/").status_code, 401)

    def test_setup_intent_creates_the_customer_once(self):
        fake = _cards_stripe()
        with patch.object(gateway, "_stripe", return_value=fake):
            first = self.client.post("/api/payments/methods/setup-intent/")
            self.client.post("/api/payments/methods/setup-intent/")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data["client_secret"], "seti_secret")
        self.assertEqual(first.data["publishable_key"], "pk_test_x")
        fake.Customer.create.assert_called_once()
        self.assertEqual(
            fake.Customer.create.call_args.kwargs["idempotency_key"], f"customer-{self.user.pk}"
        )
        fake.SetupIntent.create.assert_called_with(
            customer="cus_new", payment_method_types=["card"], usage="off_session"
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.stripe_customer_id, "cus_new")

    def test_lists_cards_without_creating_a_customer(self):
        fake = _cards_stripe()
        with patch.object(gateway, "_stripe", return_value=fake):
            res = self.client.get("/api/payments/methods/")
        self.assertEqual(res.data, {"enabled": True, "publishable_key": "pk_test_x", "cards": []})
        fake.Customer.create.assert_not_called()

    def test_lists_saved_cards(self):
        self._has_customer()
        fake = _cards_stripe(cards=[_card("pm_1", "cus_1")])
        with patch.object(gateway, "_stripe", return_value=fake):
            res = self.client.get("/api/payments/methods/")
        self.assertEqual(res.data["cards"], [{
            "id": "pm_1", "brand": "visa", "last4": "4242", "exp_month": 12, "exp_year": 2030,
        }])
        fake.PaymentMethod.list.assert_called_once_with(customer="cus_1", type="card")

    def test_removes_own_card(self):
        self._has_customer()
        fake = _cards_stripe(retrieve=lambda pm_id: _card(pm_id, "cus_1"))
        with patch.object(gateway, "_stripe", return_value=fake):
            res = self.client.delete("/api/payments/methods/pm_1/")
        self.assertEqual(res.status_code, 204)
        fake.PaymentMethod.detach.assert_called_once_with("pm_1")

    def test_cannot_remove_another_customers_card(self):
        self._has_customer()
        fake = _cards_stripe(retrieve=lambda pm_id: _card(pm_id, "cus_someone_else"))
        with patch.object(gateway, "_stripe", return_value=fake):
            res = self.client.delete("/api/payments/methods/pm_theirs/")
        self.assertEqual(res.status_code, 404)
        fake.PaymentMethod.detach.assert_not_called()

    def test_unknown_card_is_404(self):
        self._has_customer()

        def missing(pm_id):
            raise _StripeInvalidRequest("No such PaymentMethod")

        fake = _cards_stripe(retrieve=missing)
        with patch.object(gateway, "_stripe", return_value=fake):
            res = self.client.delete("/api/payments/methods/pm_nope/")
        self.assertEqual(res.status_code, 404)


@override_settings(STRIPE_SECRET_KEY="", PAYMENTS_MOCK=True)
class SavedCardsWithoutStripeTests(APITestCase):
    def setUp(self):
        user = User.objects.create_user(
            username="nocards", email="nocards@example.com", password="pw-123456"
        )
        self.client.force_authenticate(user)

    def test_page_reports_disabled(self):
        res = self.client.get("/api/payments/methods/")
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data["enabled"])

    def test_saving_a_card_is_unavailable(self):
        self.assertEqual(self.client.post("/api/payments/methods/setup-intent/").status_code, 503)
        self.assertEqual(self.client.delete("/api/payments/methods/pm_1/").status_code, 503)


# Admin pages render static links; the manifest storage needs collectstatic,
# which tests don't run, so use plain storage here.
@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class PaymentsAdminTests(TestCase):
    """Staff can see the refund queue and retry refunds that failed every
    attempt — before this, a failed refund was only a timeline note."""

    def setUp(self):
        from django.utils import timezone

        self.admin = User.objects.create_superuser(
            username="boss", email="boss@example.com", password="pw-123456"
        )
        self.client.force_login(self.admin)
        buyer = User.objects.create_user(
            username="refundee", email="refundee@example.com", password="pw-123456"
        )
        self.order = Order.objects.create(
            user=buyer, shipping_address="123 Test St", total=Decimal("80.00"),
            status=Order.Status.CANCELLED, paid_at=timezone.now(), payment_intent_id="pi_1",
        )

    def _refund(self, key, status, attempts=5):
        from payments.models import Refund

        return Refund.objects.create(
            order=self.order, amount=Decimal("80.00"), idempotency_key=key,
            status=status, attempts=attempts, last_error="Stripe is down",
        )

    def test_pages_load(self):
        from payments.models import StripeEvent

        self._refund("cancel-1", "failed")
        StripeEvent.objects.create(event_id="evt_1", type="charge.refunded")
        self.assertEqual(self.client.get("/admin/payments/refund/").status_code, 200)
        self.assertEqual(
            self.client.get("/admin/payments/refund/?status__exact=failed").status_code, 200
        )
        self.assertEqual(self.client.get("/admin/payments/stripeevent/").status_code, 200)

    def test_retry_requeues_only_failed_refunds(self):
        from payments.models import Refund

        failed = self._refund("cancel-1", Refund.Status.FAILED)
        done = self._refund("return-9", Refund.Status.SUCCEEDED, attempts=1)
        with patch.object(gateway, "_enqueue_refund") as enqueue, \
                self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(
                "/admin/payments/refund/",
                {"action": "retry_failed", "_selected_action": [failed.pk, done.pk]},
            )
        self.assertEqual(res.status_code, 302)
        enqueue.assert_called_once_with(failed.pk)
        failed.refresh_from_db()
        self.assertEqual(failed.status, Refund.Status.PENDING)
        self.assertEqual((failed.attempts, failed.last_error), (0, ""))
        self.assertEqual(failed.idempotency_key, "cancel-1")  # same key: no double refund
        done.refresh_from_db()
        self.assertEqual(done.status, Refund.Status.SUCCEEDED)
        self.assertTrue(self.order.events.filter(message__contains="retry requested").exists())

    def test_order_page_lists_its_refunds(self):
        refund = self._refund("cancel-1", "failed")
        res = self.client.get(f"/admin/orders/order/{self.order.pk}/change/")
        self.assertEqual(res.status_code, 200)
        page = res.content.decode()
        # The refund row, linking to its own page (where it can be retried).
        self.assertIn(f"/admin/payments/refund/{refund.pk}/change/", page)
        self.assertIn("cancel-1", page)
        self.assertIn("Stripe is down", page)

    def test_refunds_cannot_be_added_or_deleted_by_hand(self):
        refund = self._refund("cancel-1", "failed")
        self.assertEqual(self.client.get("/admin/payments/refund/add/").status_code, 403)
        self.assertEqual(
            self.client.get(f"/admin/payments/refund/{refund.pk}/delete/").status_code, 403
        )


class StripeApiVersionPinTests(TestCase):
    """Every server-side Stripe call uses the pinned API version, not whatever
    the installed SDK defaults to."""

    def tearDown(self):
        import stripe

        stripe.api_version = None

    @override_settings(STRIPE_SECRET_KEY="sk_test_x", STRIPE_API_VERSION="2025-02-24.acacia")
    def test_client_uses_the_pinned_version(self):
        client = gateway._stripe()
        self.assertEqual(client.api_version, "2025-02-24.acacia")

    def test_default_pin_is_set(self):
        from django.conf import settings

        self.assertRegex(settings.STRIPE_API_VERSION, r"^\d{4}-\d{2}-\d{2}\.[a-z]+$")


@override_settings(STRIPE_SECRET_KEY="sk_test_x", STRIPE_WEBHOOK_SECRET="whsec_test_secret")
class WebhookSignatureTests(TestCase):
    """construct_event with a really signed payload (no mocks): verifies the
    signature and hands back plain dicts, whichever stripe-python is
    installed (since v15 its StripeObject is no longer a dict)."""

    def tearDown(self):
        import stripe

        stripe.api_version = None

    def _signed(self, payload, secret="whsec_test_secret", timestamp=None):
        import hashlib
        import hmac
        import time

        ts = int(time.time()) if timestamp is None else timestamp
        mac = hmac.new(secret.encode(), f"{ts}.{payload}".encode(), hashlib.sha256).hexdigest()
        return f"t={ts},v1={mac}"

    def _payload(self):
        import json

        return json.dumps({
            "id": "evt_1",
            "type": "payment_intent.succeeded",
            "data": {"object": {"id": "pi_1", "amount": 8000, "metadata": {"order_id": "7"}}},
        })

    def test_valid_signature_returns_plain_dicts(self):
        payload = self._payload()
        event = gateway.construct_event(payload.encode(), self._signed(payload))
        self.assertIs(type(event), dict)
        intent = event["data"]["object"]
        self.assertIs(type(intent), dict)
        self.assertEqual(intent.get("metadata").get("order_id"), "7")  # what the views do

    def test_tampered_payload_is_rejected(self):
        payload = self._payload()
        header = self._signed(payload)
        with self.assertRaises(ValueError):
            gateway.construct_event(payload.replace("8000", "1").encode(), header)

    def test_wrong_secret_is_rejected(self):
        payload = self._payload()
        with self.assertRaises(ValueError):
            gateway.construct_event(payload.encode(), self._signed(payload, secret="whsec_other"))

    def test_stale_timestamp_is_rejected(self):
        import time

        payload = self._payload()
        old = self._signed(payload, timestamp=int(time.time()) - 3600)
        with self.assertRaises(ValueError):
            gateway.construct_event(payload.encode(), old)
