from django.core.cache import cache
from django.db import DatabaseError, connection, transaction
from django.urls import reverse

from FreelanceMarketplace.testing import MarketplaceTestCase
from notifications.models import Notification
from projects.lifecycle import EMPLOYER, IllegalTransition, transition_project
from projects.models import Project
from proposals import services as hiring
from proposals.models import Contract, Milestone, Offer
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


class MilestoneTests(MarketplaceTestCase):
    """950 split into 400 + 550."""

    PARTS = [("طراحی", 400), ("پیاده‌سازی", 550)]

    def sign(self):
        offer = self.make_offer(self.sara_proposal, milestones=self.PARTS)
        hiring.accept_offer(offer.pk)

    def deliver_and_approve(self):
        delivery = submit_delivery(
            self.project.pk, self.sara,
            title="Work", description="Done", result_url="https://example.com", uploaded=None,
        )
        return approve_delivery(self.project.pk, delivery.pk)

    def status(self):
        return Project.objects.get(pk=self.project.pk).status

    def test_each_approval_pays_its_part(self):
        self.sign()
        self.assertFalse(self.deliver_and_approve())
        self.assertEqual(self.status(), "in_progress")
        self.assertEqual(services.balance(self.sara), 400)
        self.assertEqual(services.held_amount(self.employer), 550)
        self.assertTrue(self.deliver_and_approve())
        self.assertEqual(self.status(), "completed")
        self.assertEqual(services.balance(self.sara), 950)
        self.assertEqual(Escrow.objects.get().status, "released")
        self.assertEqual(Transaction.objects.filter(user=self.sara).count(), 2)

    def test_cancelling_between_milestones_refunds_the_rest(self):
        self.sign()
        self.deliver_and_approve()
        transition_project(self.project.pk, Project.Status.CANCELLED, EMPLOYER)
        self.assertEqual(services.balance(self.sara), 400)
        self.assertEqual(services.balance(self.employer), 100_000 - 400)

    def test_after_the_freelancer_returns_the_money_nothing_more_is_paid(self):
        self.sign()
        self.deliver_and_approve()
        services.give_back(self.project.pk, self.sara.pk)
        self.deliver_and_approve()
        self.assertEqual(services.balance(self.sara), 400)
        self.assertEqual(services.balance(self.employer), 100_000 - 400)

    def test_the_parts_must_add_up(self):
        for parts in ([("a", 400), ("b", 400)], [("a", 950)]):
            with self.assertRaises(hiring.HiringError):
                self.make_offer(self.sara_proposal, milestones=parts)
        self.assertFalse(Offer.objects.exists())

    def test_the_database_guards_the_milestones(self):
        self.sign()
        forbidden = [
            lambda: Milestone.objects.update(amount=1),
            lambda: Milestone.objects.all().delete(),
            lambda: Escrow.objects.update(released_amount=400),  # nothing approved yet
            lambda: Project.objects.filter(pk=self.project.pk).update(status="completed"),
        ]
        for action in forbidden:
            with self.assertRaises(DatabaseError), transaction.atomic():
                action()
        self.assertEqual(services.balance(self.sara), 0)

    def test_the_database_checks_the_sum_at_commit(self):
        offer = self.make_offer(self.sara_proposal)
        with self.assertRaises(DatabaseError), transaction.atomic():
            Milestone.objects.create(offer=offer, position=1, title="only one", amount=950)
            connection.cursor().execute("SET CONSTRAINTS ALL IMMEDIATE")

    def test_offer_form_and_pages(self):
        self.client.force_login(self.employer)
        url = reverse("proposals:offer_create", args=[self.sara_proposal.pk])
        data = {
            "amount": "950", "duration_days": "7", "terms": "Terms",
            "milestone_title_1": "طراحی", "milestone_amount_1": "400",
            "milestone_title_2": "پیاده‌سازی", "milestone_amount_2": "500",
        }
        self.assertContains(self.client.post(url, data), "برابر مبلغ قرارداد")
        response = self.client.post(url, {**data, "milestone_amount_2": "550"}, follow=True)
        self.assertContains(response, "مراحل پرداخت")
        hiring.accept_offer(Offer.objects.get().pk)
        workspace = reverse("workspace:detail", args=[self.project.pk])
        self.assertContains(self.client.get(workspace), "مرحله‌ی فعلی")
