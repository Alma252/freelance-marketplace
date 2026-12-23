from django.core.cache import cache
from django.db import DatabaseError, transaction
from django.urls import reverse

from FreelanceMarketplace.testing import MarketplaceTestCase
from notifications.models import Notification
from projects.lifecycle import EMPLOYER, IllegalTransition, transition_project
from projects.models import Project
from proposals import services as hiring
from proposals.models import Contract, Offer
from workspace.deliveries import approve_delivery, submit_delivery

from . import services
from .models import Escrow, Transaction, Wallet


class EscrowTests(MarketplaceTestCase):
    """The employer starts with 100,000 and the offer is 950."""

    def deliver(self):
        return submit_delivery(
            self.project.pk, self.sara,
            title="Work", description="Done", result_url="https://example.com", uploaded=None,
        )

    def cancel(self):
        return transition_project(self.project.pk, Project.Status.CANCELLED, EMPLOYER)

    def assert_money(self, employer, freelancer, status):
        self.assertEqual(services.balance(self.employer), employer)
        self.assertEqual(services.balance(self.sara), freelancer)
        self.assertEqual(Escrow.objects.get().status, status)

    def test_signing_the_contract_puts_the_amount_aside(self):
        self.sign_contract()
        self.assert_money(99_050, 0, "held")
        self.assertEqual(services.held_amount(self.employer), 950)

    def test_approving_the_delivery_pays_the_freelancer(self):
        self.sign_contract()
        delivery = self.deliver()
        approve_delivery(self.project.pk, delivery.pk)
        self.assert_money(99_050, 950, "released")
        self.assertTrue(
            Notification.objects.filter(user=self.sara, title__contains="واریز").exists()
        )

    def test_cancelling_before_any_delivery_refunds_the_employer(self):
        self.sign_contract()
        self.cancel()
        self.assert_money(100_000, 0, "refunded")

    def test_delivered_work_cannot_be_cancelled_away(self):
        self.sign_contract()
        self.deliver()
        with self.assertRaises(IllegalTransition):
            self.cancel()
        # the database refuses it too
        with self.assertRaises(DatabaseError), transaction.atomic():
            Project.objects.filter(pk=self.project.pk).update(status="cancelled")
        self.assert_money(99_050, 0, "held")

    def test_freelancer_can_return_the_money(self):
        self.sign_contract()
        self.deliver()
        url = reverse("workspace:give_back", args=[self.project.pk])
        self.client.force_login(self.employer)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.sara)
        self.client.post(url)
        self.assert_money(100_000, 0, "refunded")
        self.cancel()  # nothing is held any more

    def test_offer_needs_enough_money(self):
        with self.assertRaises(hiring.InsufficientFunds):
            self.make_offer(self.sara_proposal, amount=200_000)
        self.assertFalse(Offer.objects.exists())

    def test_accepting_fails_cleanly_if_the_money_is_gone(self):
        offer = self.make_offer(self.sara_proposal)
        services.withdraw(self.employer, 100_000)
        with self.assertRaises(hiring.InsufficientFunds):
            hiring.accept_offer(offer.pk)
        self.assertFalse(Contract.objects.exists())
        offer.refresh_from_db()
        self.assertEqual(offer.status, "pending")
        self.assertTrue(
            Notification.objects.filter(user=self.employer, title__contains="کافی نیست").exists()
        )

    def test_hourly_contract_has_no_escrow(self):
        project = self.make_project(self.employer, pricing_type="hourly", budget=50)
        proposal = self.make_proposal(
            project, self.stranger, estimated_days=None, estimated_hours=10
        )
        hiring.accept_offer(self.make_offer(proposal, amount=500_000).pk)
        self.assertFalse(Escrow.objects.exists())

    def test_the_database_guards_the_money(self):
        self.sign_contract()
        forbidden = [
            lambda: Wallet.objects.filter(user=self.employer).update(balance=10**9),
            lambda: Transaction.objects.update(amount=1),
            lambda: Transaction.objects.create(user=self.sara, kind="withdraw", amount=-1),
            lambda: Escrow.objects.update(status="released"),  # project not completed
            lambda: Escrow.objects.update(amount=1),
            lambda: Escrow.objects.all().delete(),
        ]
        for action in forbidden:
            with self.assertRaises(DatabaseError), transaction.atomic():
                action()
        self.assert_money(99_050, 0, "held")


class WalletPageTests(MarketplaceTestCase):
    def post(self, name, user, amount):
        cache.clear()  # the rate limiter counts in the cache
        self.client.force_login(user)
        return self.client.post(reverse(f"wallet:{name}"), {"amount": amount}, follow=True)

    def test_deposit_and_withdraw(self):
        self.post("deposit", self.sara, 50_000)
        self.post("withdraw", self.sara, 20_000)
        self.assertEqual(services.balance(self.sara), 30_000)
        self.assertContains(self.client.get(reverse("wallet:detail")), "30,000")

    def test_bad_amounts_are_refused(self):
        for amount in ("-5", "0", "9999", "12.5", "abc", "", 10**10):
            self.post("deposit", self.sara, amount)
        self.post("withdraw", self.sara, 50_000)  # more than the balance
        self.assertFalse(Transaction.objects.filter(user=self.sara).exists())

    def test_each_user_sees_only_their_own_history(self):
        self.client.force_login(self.sara)
        response = self.client.get(reverse("wallet:detail"))
        self.assertNotContains(response, "100,000")

    def test_admin_has_no_wallet(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("wallet:detail")).status_code, 403)
        self.assertEqual(self.post("deposit", self.admin, 50_000).status_code, 403)
