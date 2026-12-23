from datetime import timedelta

from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from FreelanceMarketplace.testing import MarketplaceTestCase
from notifications.automations import remind_interviews
from notifications.models import Notification
from proposals import services as hiring

from . import services
from .models import Interview, InterviewSlot


def later(days=2, hours=0):
    moment = timezone.now() + timedelta(days=days, hours=hours)
    return moment.replace(second=0, microsecond=0)


class InterviewCase(MarketplaceTestCase):
    def propose(self, proposal=None, slots=None, minutes=30):
        return services.propose(
            (proposal or self.sara_proposal).pk, slots=slots or [later()],
            duration_minutes=minutes, location="https://meet.example.com/room",
        )

    def schedule(self, proposal=None, at=None):
        interview = self.propose(proposal, [at or later()])
        return services.accept(interview.pk, interview.slots.get().pk)

    def status(self, interview):
        return Interview.objects.get(pk=interview.pk).status

    def kinds(self, user):
        return list(
            Notification.objects.filter(user=user, kind="interview").values_list("title", flat=True)
        )


class SchedulingTests(InterviewCase):
    def test_employer_offers_times_and_freelancer_picks_one(self):
        self.client.force_login(self.employer)
        url = reverse("interviews:propose", args=[self.sara_proposal.pk])
        second = timezone.localtime(later(3))
        response = self.client.post(url, {
            "slot_1": timezone.localtime(later(2)).strftime("%Y-%m-%dT%H:%M"),
            "slot_2": second.strftime("%Y-%m-%dT%H:%M"),
            "duration_minutes": "45", "location": "تماس تلفنی",
        })
        self.assertRedirects(response, reverse("interviews:list"))
        interview = Interview.objects.get()
        self.assertEqual(interview.slots.count(), 2)
        self.assertEqual(len(self.kinds(self.sara)), 1)

        self.client.force_login(self.sara)
        chosen = interview.slots.last()
        self.client.post(reverse("interviews:accept", args=[interview.pk]), {"slot": chosen.pk})
        interview.refresh_from_db()
        self.assertEqual(interview.status, "scheduled")
        self.assertEqual(interview.starts_at, second)  # typed as local time
        self.assertEqual(len(self.kinds(self.employer)), 1)

    def test_only_the_two_sides_have_access(self):
        interview = self.propose()
        propose_url = reverse("interviews:propose", args=[self.sara_proposal.pk])
        accept_url = reverse("interviews:accept", args=[interview.pk])
        cancel_url = reverse("interviews:cancel", args=[interview.pk])

        for user in (self.reza, self.stranger):
            self.client.force_login(user)
            self.assertEqual(self.client.get(propose_url).status_code, 404)
            self.assertEqual(self.client.post(accept_url, {"slot": 1}).status_code, 404)
            self.assertEqual(self.client.post(cancel_url).status_code, 404)
            self.assertNotContains(self.client.get(reverse("interviews:list")), "meet.example.com")

        self.client.force_login(self.employer)  # cannot choose for the freelancer
        self.assertEqual(self.client.post(accept_url, {"slot": 1}).status_code, 404)
        self.client.force_login(self.sara)
        self.assertEqual(self.client.get(propose_url).status_code, 404)
        self.assertContains(self.client.get(reverse("interviews:list")), "meet.example.com")

    def test_times_must_be_future_distinct_and_at_most_three(self):
        bad = (
            [timezone.now() - timedelta(days=1)],
            [later(90)],
            [later(1), later(1)],
            [later(1), later(2), later(3), later(4)],
        )
        for slots in bad:
            with self.assertRaises(services.InterviewError):
                self.propose(slots=slots)
        self.assertFalse(Interview.objects.exists())

    def test_one_active_interview_per_proposal(self):
        interview = self.propose()
        with self.assertRaises(services.InterviewError):
            self.propose()
        services.decline(interview.pk)
        self.schedule()
        with self.assertRaises(services.InterviewError):
            self.propose()

    def test_time_of_another_interview_cannot_be_chosen(self):
        first = self.propose(slots=[later(5)])
        with self.assertRaises(services.InterviewError):
            services.accept(self.propose(self.reza_proposal).pk, first.slots.get().pk)

    def test_the_employer_cannot_have_two_interviews_at_once(self):
        self.schedule(at=later(2))
        other = self.propose(self.reza_proposal, [later(2) + timedelta(minutes=15)])
        with self.assertRaises(services.InterviewError):
            services.accept(other.pk, other.slots.get().pk)
        # the database refuses it too
        with self.assertRaises(DatabaseError), transaction.atomic():
            Interview.objects.filter(pk=other.pk).update(
                status="scheduled", starts_at=other.slots.get().starts_at
            )
        # right after the first one is fine
        after = self.propose_after_decline(other, later(2) + timedelta(minutes=30))
        services.accept(after.pk, after.slots.get().pk)

    def propose_after_decline(self, old, at):
        services.decline(old.pk)
        return self.propose(self.reza_proposal, [at])

    def test_offered_times_cannot_be_changed_in_the_database(self):
        interview = self.propose()
        with self.assertRaises(DatabaseError), transaction.atomic():
            InterviewSlot.objects.filter(interview=interview).update(starts_at=later(9))


class CancellingTests(InterviewCase):
    def test_who_can_cancel(self):
        interview = self.propose()
        with self.assertRaises(services.InterviewError):
            services.cancel(interview.pk, self.sara)  # not chosen yet: she declines instead
        services.cancel(interview.pk, self.employer)
        self.assertEqual(self.status(interview), "cancelled")

        interview = self.schedule()
        services.cancel(interview.pk, self.sara)
        self.assertEqual(self.status(interview), "cancelled")
        with self.assertRaises(services.InterviewError):
            services.cancel(interview.pk, self.employer)

    def test_rejected_or_withdrawn_proposal_cancels_its_interview(self):
        sara = self.schedule(self.sara_proposal, later(2))
        reza = self.propose(self.reza_proposal)
        hiring.reject_proposal(self.sara_proposal.pk)
        hiring.withdraw_proposal(self.reza_proposal.pk)
        self.assertEqual(self.status(sara), "cancelled")
        self.assertEqual(self.status(reza), "cancelled")

    def test_hiring_cancels_the_coming_interviews(self):
        sara = self.schedule(self.sara_proposal, later(2))
        reza = self.propose(self.reza_proposal)
        self.sign_contract()
        self.assertEqual(self.status(sara), "cancelled")
        self.assertEqual(self.status(reza), "cancelled")
        with self.assertRaises(services.InterviewError):
            self.propose(self.reza_proposal)


class ReminderTests(InterviewCase):
    def test_both_sides_are_reminded_once_a_day_before(self):
        interview = self.schedule(at=later(3))
        self.assertEqual(remind_interviews(), 0)  # still too early
        day_before = interview.starts_at - timedelta(hours=20)
        self.assertEqual(remind_interviews(now=day_before), 2)
        self.assertEqual(remind_interviews(now=day_before), 0)
