from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from FreelanceMarketplace.testing import MarketplaceTestCase
from projects.lifecycle import EMPLOYER, transition_project
from projects.models import Project
from notifications.models import Notification
from workspace.models import Conversation

from . import services
from .models import Contract, Invitation, Offer, Proposal


class ProposalSubmitTests(MarketplaceTestCase):
    data = {"amount": "500", "cover_letter": "I can do it", "estimated_days": "5"}

    def submit(self, user):
        self.client.force_login(user)
        return self.client.post(
            reverse("proposals:submit", args=[self.project.pk]), self.data
        )

    def test_freelancer_can_send_a_proposal(self):
        self.assertRedirects(self.submit(self.stranger), reverse("proposals:mine"))
        self.assertTrue(
            Proposal.objects.filter(project=self.project, freelancer=self.stranger).exists()
        )

    def test_duplicate_proposal_is_refused(self):
        self.submit(self.sara)
        self.assertEqual(
            Proposal.objects.filter(project=self.project, freelancer=self.sara).count(), 1
        )

    def test_duplicate_proposal_is_refused_by_the_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_proposal(self.project, self.sara)

    def test_owner_cannot_send_a_proposal_for_own_project(self):
        self.submit(self.employer)
        self.assertFalse(Proposal.objects.filter(freelancer=self.employer).exists())

    def test_admin_cannot_send_a_proposal(self):
        self.assertEqual(self.submit(self.admin).status_code, 403)


class ProposalManagementTests(MarketplaceTestCase):
    def test_review_page_and_shortlist_filter(self):
        self.client.force_login(self.employer)
        self.client.post(
            reverse("proposals:shortlist", args=[self.sara_proposal.pk]), {"shortlisted": "1"}
        )
        url = reverse("proposals:review", args=[self.project.pk])
        self.assertEqual(len(self.client.get(url).context["proposals"]), 2)
        shortlisted = self.client.get(url, {"show": "shortlist"}).context["proposals"]
        self.assertEqual([p.pk for p in shortlisted], [self.sara_proposal.pk])

        self.client.post(
            reverse("proposals:shortlist", args=[self.sara_proposal.pk]), {"shortlisted": "0"}
        )
        self.sara_proposal.refresh_from_db()
        self.assertIsNone(self.sara_proposal.shortlisted_at)

    def test_only_the_owner_manages_proposals(self):
        pk = self.sara_proposal.pk
        for user in (self.sara, self.reza, self.stranger, self.admin):
            self.client.force_login(user)
            self.assertEqual(
                self.client.get(reverse("proposals:review", args=[self.project.pk])).status_code, 404
            )
            for name in ("shortlist", "reject", "conversation_start", "offer_create"):
                response = self.client.post(reverse(f"proposals:{name}", args=[pk]))
                self.assertEqual(response.status_code, 404, (user, name))
        self.sara_proposal.refresh_from_db()
        self.assertEqual(self.sara_proposal.status, Proposal.Status.PENDING)

    def test_rejecting_a_proposal_voids_its_offer(self):
        offer = self.make_offer(self.sara_proposal)
        services.reject_proposal(self.sara_proposal.pk)
        offer.refresh_from_db()
        self.assertEqual(offer.status, Offer.Status.VOIDED)
        self.assertIsNotNone(offer.responded_at)


class OfferTests(MarketplaceTestCase):
    def test_employer_sends_an_offer(self):
        self.client.force_login(self.employer)
        url = reverse("proposals:offer_create", args=[self.sara_proposal.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"amount": "950", "duration_days": "7", "terms": "Terms"})
        offer = Offer.objects.get(proposal=self.sara_proposal)
        self.assertEqual((offer.status, offer.duration_days), (Offer.Status.PENDING, 7))
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, Project.Status.OPEN)

    def test_invalid_terms_are_refused(self):
        self.client.force_login(self.employer)
        url = reverse("proposals:offer_create", args=[self.sara_proposal.pk])
        for bad in ({"amount": "0"}, {"duration_days": "0"}, {"terms": "   "}):
            data = {"amount": "950", "duration_days": "7", "terms": "Terms", **bad}
            self.assertEqual(self.client.post(url, data).status_code, 200, bad)
        self.assertFalse(Offer.objects.exists())

    def test_one_pending_offer_per_proposal(self):
        self.make_offer(self.sara_proposal)
        with self.assertRaises(services.HiringError):
            self.make_offer(self.sara_proposal)

    def test_offers_to_several_freelancers_at_the_same_time(self):
        self.make_offer(self.sara_proposal)
        self.make_offer(self.reza_proposal)
        self.assertEqual(Offer.objects.filter(status=Offer.Status.PENDING).count(), 2)

    def test_only_the_two_sides_see_an_offer(self):
        url = reverse("proposals:offer", args=[self.make_offer(self.sara_proposal).pk])
        for user, code in (
            (self.employer, 200), (self.sara, 200),
            (self.reza, 404), (self.stranger, 404), (self.admin, 404),
        ):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, code, user)

    def test_only_the_freelancer_may_answer(self):
        offer = self.make_offer(self.sara_proposal)
        for user in (self.employer, self.reza, self.admin):
            self.client.force_login(user)
            for name in ("offer_accept", "offer_decline"):
                response = self.client.post(reverse(f"proposals:{name}", args=[offer.pk]))
                self.assertEqual(response.status_code, 404)
        offer.refresh_from_db()
        self.assertEqual(offer.status, Offer.Status.PENDING)

    def test_declining_keeps_the_proposal_open_for_a_new_offer(self):
        offer = self.make_offer(self.sara_proposal)
        self.client.force_login(self.sara)
        self.client.post(reverse("proposals:offer_decline", args=[offer.pk]))
        offer.refresh_from_db()
        self.sara_proposal.refresh_from_db()
        self.assertEqual(offer.status, Offer.Status.DECLINED)
        self.assertEqual(self.sara_proposal.status, Proposal.Status.PENDING)
        self.make_offer(self.sara_proposal, amount=1000)

    def test_a_withdrawn_offer_cannot_be_accepted(self):
        offer = self.make_offer(self.sara_proposal)
        services.withdraw_offer(offer.pk)
        with self.assertRaises(services.HiringError):
            services.accept_offer(offer.pk)
        self.assertFalse(Contract.objects.exists())

    def test_cancelling_the_project_voids_offers(self):
        offer = self.make_offer(self.sara_proposal)
        transition_project(self.project.pk, Project.Status.CANCELLED, EMPLOYER)
        offer.refresh_from_db()
        self.assertEqual(offer.status, Offer.Status.VOIDED)


class ContractTests(MarketplaceTestCase):
    def test_accepting_an_offer_starts_the_contract(self):
        offer = self.make_offer(self.sara_proposal)
        other_offer = self.make_offer(self.reza_proposal)
        self.client.force_login(self.sara)
        response = self.client.post(reverse("proposals:offer_accept", args=[offer.pk]))
        self.assertRedirects(response, reverse("workspace:detail", args=[self.project.pk]))

        for obj in (self.project, self.sara_proposal, self.reza_proposal, offer, other_offer):
            obj.refresh_from_db()
        contract = Contract.objects.get(project=self.project)
        self.assertEqual(contract.offer, offer)
        self.assertEqual(contract.due_date, timezone.localdate() + timedelta(days=7))
        self.assertEqual(self.project.status, Project.Status.IN_PROGRESS)
        self.assertEqual(self.sara_proposal.status, Proposal.Status.ACCEPTED)
        self.assertEqual(self.reza_proposal.status, Proposal.Status.REJECTED)
        self.assertEqual(offer.status, Offer.Status.ACCEPTED)
        self.assertEqual(other_offer.status, Offer.Status.VOIDED)
        self.assertTrue(
            Conversation.objects.filter(project=self.project, freelancer=self.sara).exists()
        )

    def test_acceptance_is_all_or_nothing(self):
        offer = self.make_offer(self.sara_proposal)
        with mock.patch.object(Contract.objects, "create", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                services.accept_offer(offer.pk)
        for obj in (self.project, self.sara_proposal, self.reza_proposal, offer):
            obj.refresh_from_db()
        self.assertEqual(self.project.status, Project.Status.OPEN)
        self.assertEqual(self.sara_proposal.status, Proposal.Status.PENDING)
        self.assertEqual(self.reza_proposal.status, Proposal.Status.PENDING)
        self.assertEqual(offer.status, Offer.Status.PENDING)

    def test_second_contract_is_impossible(self):
        other_offer = self.make_offer(self.reza_proposal)
        contract = self.sign_contract()
        with self.assertRaises(services.HiringError):
            services.accept_offer(other_offer.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Contract.objects.create(project=self.project, offer=contract.offer)
        self.assertEqual(Contract.objects.filter(project=self.project).count(), 1)

    def test_no_offer_after_the_contract(self):
        self.sign_contract()
        with self.assertRaises(services.HiringError):
            self.make_offer(self.reza_proposal)

    def test_history_is_permanent(self):
        contract = self.sign_contract()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Contract.objects.filter(pk=contract.pk).update(due_date=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Offer.objects.filter(pk=contract.offer_id).update(amount=1)


class InvitationTests(MarketplaceTestCase):
    def invite(self, user, target, project=None, message="بیا همکاری کنیم"):
        cache.clear()  # the rate limiter counts in the cache
        self.client.force_login(user)
        return self.client.post(
            reverse("proposals:invite", args=[target.pk]),
            {"project": (project or self.project).pk, "message": message},
        )

    def test_invited_freelancer_is_notified_and_sees_the_message(self):
        self.invite(self.employer, self.stranger)
        invitation = Invitation.objects.get()
        self.assertEqual(invitation.status, "pending")
        self.assertTrue(Notification.objects.filter(user=self.stranger).exists())
        self.client.force_login(self.stranger)
        for url in (reverse("proposals:invitations"),
                    reverse("projects:detail", args=[self.project.pk])):
            self.assertContains(self.client.get(url), "بیا همکاری کنیم")

    def test_sending_a_proposal_answers_the_invitation(self):
        self.invite(self.employer, self.stranger)
        self.make_proposal(self.project, self.stranger)
        self.assertEqual(Invitation.objects.get().status, "applied")

    def test_declined_invitation_cannot_be_sent_again(self):
        self.invite(self.employer, self.stranger)
        invitation = Invitation.objects.get()
        self.client.force_login(self.stranger)
        self.client.post(reverse("proposals:invitation_decline", args=[invitation.pk]))
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, "declined")
        self.assertTrue(Notification.objects.filter(user=self.employer, title__contains="رد شد").exists())
        self.invite(self.employer, self.stranger)
        self.assertEqual(Invitation.objects.count(), 1)

    def test_only_the_owner_of_an_open_project_invites(self):
        draft = self.make_project(self.employer, status=Project.Status.DRAFT)
        self.invite(self.sara, self.stranger)              # not the owner
        self.invite(self.employer, self.stranger, draft)   # not open
        self.invite(self.employer, self.employer)          # himself
        self.invite(self.employer, self.admin)             # an admin
        self.invite(self.employer, self.sara)              # already sent a proposal
        self.assertFalse(Invitation.objects.exists())

    def test_others_cannot_decline_or_read_the_invitation(self):
        self.invite(self.employer, self.stranger)
        invitation = Invitation.objects.get()
        self.client.force_login(self.reza)
        response = self.client.post(
            reverse("proposals:invitation_decline", args=[invitation.pk])
        )
        self.assertEqual(response.status_code, 404)
        self.assertNotContains(self.client.get(reverse("proposals:invitations")), "بیا همکاری کنیم")

    def test_the_database_refuses_a_second_answer(self):
        self.invite(self.employer, self.stranger)
        self.make_proposal(self.project, self.stranger)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Invitation.objects.update(status="pending")

    def test_profile_offers_only_projects_that_can_still_be_invited(self):
        self.client.force_login(self.employer)
        url = reverse("profiles:public", args=[self.stranger.pk])
        self.assertContains(self.client.get(url), "ارسال دعوت")
        self.invite(self.employer, self.stranger)
        page = self.client.get(url)
        self.assertNotContains(page, "ارسال دعوت")
        self.assertContains(page, "دعوت به پروژه")
        self.assertContains(page, "در انتظار پاسخ")
