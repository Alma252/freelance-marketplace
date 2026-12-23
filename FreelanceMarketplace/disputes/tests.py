from django.core.cache import cache
from django.db import DatabaseError, transaction
from django.urls import reverse

from FreelanceMarketplace.testing import MarketplaceTestCase
from projects.lifecycle import EMPLOYER, IllegalTransition, transition_project
from projects.models import Project
from proposals import services as hiring
from wallet import services as wallet
from wallet.models import Escrow
from workspace.deliveries import DeliveryError, approve_delivery, request_revision, submit_delivery

from . import services
from .models import Dispute

REASON = "کار تحویل‌شده با توافق ما فرق دارد."


class DisputeTests(MarketplaceTestCase):
    def setUp(self):
        cache.clear()
        self.sign_contract()  # 950 is now in escrow

    def deliver(self):
        return submit_delivery(
            self.project.pk, self.sara,
            title="Work", description="Done", result_url="https://example.com", uploaded=None,
        )

    def status(self):
        return Project.objects.get(pk=self.project.pk).status

    def open(self, user=None):
        return services.open_dispute(self.project.pk, user or self.sara, REASON)

    def rule(self, dispute, outcome):
        services.resolve_dispute(dispute.pk, self.admin, outcome, "بررسی شد.")

    def test_project_is_frozen_while_the_dispute_is_open(self):
        delivery = self.deliver()
        self.open()
        for action in (
            lambda: approve_delivery(self.project.pk, delivery.pk),
            lambda: request_revision(self.project.pk, delivery.pk, self.employer, "again"),
        ):
            with self.assertRaises(DeliveryError):
                action()
        with self.assertRaises(IllegalTransition):
            transition_project(self.project.pk, Project.Status.CANCELLED, EMPLOYER)
        with self.assertRaises(DatabaseError), transaction.atomic():
            Project.objects.filter(pk=self.project.pk).update(status="completed")
        self.assertEqual(self.status(), "submitted")

    def test_ruling_for_the_freelancer_completes_and_pays(self):
        self.deliver()
        self.rule(self.open(), "freelancer")
        self.assertEqual(self.status(), "completed")
        self.assertEqual(wallet.balance(self.sara), 950)

    def test_ruling_for_the_freelancer_without_a_pending_delivery(self):
        self.rule(self.open(), "freelancer")
        self.assertEqual(self.status(), "completed")
        self.assertEqual(Escrow.objects.get().status, "released")

    def test_ruling_for_the_employer_cancels_and_refunds(self):
        self.deliver()  # delivered work: only a ruling can cancel now
        self.rule(self.open(self.employer), "employer")
        self.assertEqual(self.status(), "cancelled")
        self.assertEqual(wallet.balance(self.employer), 100_000)

    def test_withdrawing_unfreezes_the_project(self):
        delivery = self.deliver()
        self.open()
        with self.assertRaises(services.DisputeError):
            services.withdraw_dispute(self.project.pk, self.employer)  # not the opener
        services.withdraw_dispute(self.project.pk, self.sara)
        approve_delivery(self.project.pk, delivery.pk)
        self.assertEqual(self.status(), "completed")

    def test_who_may_open_and_who_may_rule(self):
        with self.assertRaises(services.DisputeError):
            self.open(self.stranger)
        dispute = self.open()
        with self.assertRaises(services.DisputeError):
            self.open(self.employer)  # one open dispute per project
        with self.assertRaises(services.DisputeError):
            services.resolve_dispute(dispute.pk, self.employer, "employer", "no")
        with self.assertRaises(DatabaseError), transaction.atomic():
            Dispute.objects.filter(pk=dispute.pk).update(
                status="resolved", outcome="employer",
                resolved_by=self.employer, admin_note="x",
            )

    def test_pages_and_access(self):
        self.client.force_login(self.stranger)
        url = reverse("disputes:open", args=[self.project.pk])
        self.assertEqual(self.client.post(url, {"reason": REASON}).status_code, 403)
        self.client.force_login(self.sara)
        self.client.post(url, {"reason": REASON})
        dispute = Dispute.objects.get()
        workspace = reverse("workspace:detail", args=[self.project.pk])
        self.assertContains(self.client.get(workspace), "منتظر رأی مدیر")
        detail = reverse("panel:dispute", args=[dispute.pk])
        self.assertEqual(self.client.get(detail).status_code, 403)

        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("panel:disputes")), "Test project")
        self.assertContains(self.client.get(detail), REASON)
        self.client.post(
            reverse("panel:dispute_resolve", args=[dispute.pk]),
            {"outcome": "freelancer", "note": "کار کامل است."},
        )
        self.client.force_login(self.sara)
        self.assertContains(self.client.get(workspace), "کار کامل است.")


class DisputeWithMilestonesTests(MarketplaceTestCase):
    """950 split into 400 + 550; the first part is already paid."""

    def setUp(self):
        offer = self.make_offer(self.sara_proposal, milestones=[("a", 400), ("b", 550)])
        hiring.accept_offer(offer.pk)
        delivery = submit_delivery(
            self.project.pk, self.sara,
            title="Work", description="Done", result_url="https://example.com", uploaded=None,
        )
        approve_delivery(self.project.pk, delivery.pk)

    def rule(self, outcome):
        dispute = services.open_dispute(self.project.pk, self.sara, REASON)
        services.resolve_dispute(dispute.pk, self.admin, outcome, "بررسی شد.")

    def test_ruling_moves_only_what_is_left(self):
        self.rule("employer")
        self.assertEqual(wallet.balance(self.sara), 400)
        self.assertEqual(wallet.balance(self.employer), 100_000 - 400)

    def test_ruling_for_the_freelancer_pays_the_rest(self):
        self.rule("freelancer")
        self.assertEqual(wallet.balance(self.sara), 950)
        self.assertEqual(Project.objects.get(pk=self.project.pk).status, "completed")
