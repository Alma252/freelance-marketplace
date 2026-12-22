import logging
from datetime import date, timedelta
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse

from FreelanceMarketplace.testing import MarketplaceTestCase
from accounts.models import User
from projects.lifecycle import EMPLOYER, transition_project
from projects.models import Project
from proposals import services as hiring
from proposals.models import Contract
from workspace.conversations import send_message
from workspace.deliveries import approve_delivery, request_revision, submit_delivery

from . import automations
from .models import Notification
from .services import notify, unread_count

K = Notification.Kind
E = Notification.EmailStatus


def titles(user):
    return list(
        Notification.objects.filter(user=user).order_by("id").values_list("title", flat=True)
    )


class EventTests(MarketplaceTestCase):
    def test_new_proposal_notifies_the_employer(self):
        self.client.force_login(self.stranger)
        self.client.post(
            reverse("proposals:submit", args=[self.project.pk]),
            {"amount": "500", "cover_letter": "Hi", "estimated_days": "5"},
        )
        n = Notification.objects.get(user=self.employer)
        self.assertEqual((n.kind, n.email_status), (K.PROPOSAL, E.PENDING))
        self.assertEqual(n.url, reverse("proposals:review", args=[self.project.pk]))

    def test_offer_and_acceptance(self):
        offer = self.make_offer(self.sara_proposal)
        self.assertEqual(Notification.objects.get(user=self.sara).kind, K.OFFER)
        hiring.accept_offer(offer.pk)
        self.assertIn("پذیرفته شد", titles(self.employer)[-1])
        # the freelancer who was not chosen hears about it too
        self.assertEqual(len(titles(self.reza)), 1)

    def test_declined_offer_notifies_the_employer(self):
        hiring.decline_offer(self.make_offer(self.sara_proposal).pk)
        self.assertIn("رد شد", titles(self.employer)[-1])

    def test_rolled_back_event_leaves_no_notification(self):
        offer = self.make_offer(self.sara_proposal)
        before = Notification.objects.count()
        with mock.patch.object(Contract.objects, "create", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                hiring.accept_offer(offer.pk)
        self.assertEqual(Notification.objects.count(), before)

    def test_messages_are_grouped_until_the_conversation_is_opened(self):
        conversation = hiring.start_conversation(self.sara_proposal.pk)
        for text in ("one", "two", "three"):
            send_message(conversation, self.employer, text)
        self.assertEqual(len(titles(self.sara)), 1)
        self.assertEqual(titles(self.employer), [])

        self.client.force_login(self.sara)
        self.client.get(reverse("workspace:conversation", args=[conversation.pk]))
        self.assertEqual(unread_count(self.sara), 0)
        send_message(conversation, self.employer, "four")
        self.assertEqual(unread_count(self.sara), 1)

    def test_delivery_revision_and_approval(self):
        self.sign_contract()

        def deliver():
            return submit_delivery(
                self.project.pk, self.sara, title="Work", description="Done",
                result_url="https://example.com", uploaded=None,
            )

        request_revision(self.project.pk, deliver().pk, self.employer, "Fix the header")
        approve_delivery(self.project.pk, deliver().pk)
        delivered = Notification.objects.filter(user=self.employer, kind=K.DELIVERY)
        self.assertEqual(delivered.count(), 2)
        answers = Notification.objects.filter(user=self.sara, kind=K.DELIVERY).order_by("id")
        self.assertEqual(answers[0].body, "Fix the header")
        self.assertIn("تکمیل شد", answers[1].title)

    def test_cancelled_project_notifies_the_waiting_freelancers(self):
        transition_project(self.project.pk, Project.Status.CANCELLED, EMPLOYER)
        for user in (self.sara, self.reza):
            self.assertEqual(Notification.objects.get(user=user).kind, K.PROJECT)


class NotificationPageTests(MarketplaceTestCase):
    def setUp(self):
        self.n = notify(self.sara.pk, K.PROJECT, "For Sara", url="/projects/")

    def test_list_shows_only_own_notifications(self):
        self.client.force_login(self.sara)
        self.assertContains(self.client.get(reverse("notifications:list")), "For Sara")
        self.client.force_login(self.reza)
        self.assertNotContains(self.client.get(reverse("notifications:list")), "For Sara")

    def test_open_marks_as_read_and_redirects(self):
        self.client.force_login(self.sara)
        response = self.client.post(reverse("notifications:open", args=[self.n.pk]))
        self.assertRedirects(response, "/projects/", fetch_redirect_response=False)
        self.assertEqual(unread_count(self.sara), 0)

    def test_others_cannot_open_or_read_it(self):
        self.client.force_login(self.reza)
        response = self.client.post(reverse("notifications:open", args=[self.n.pk]))
        self.assertEqual(response.status_code, 404)
        self.client.post(reverse("notifications:read_all"))
        self.assertEqual(unread_count(self.sara), 1)

    def test_external_url_is_refused_by_the_database(self):
        for url in ("https://evil.example", "//evil.example"):
            with self.assertRaises(IntegrityError), transaction.atomic():
                notify(self.sara.pk, K.PROJECT, "x", url=url)


@override_settings(SITE_URL="https://site.test")
class EmailTests(MarketplaceTestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def test_queued_email_is_sent_once(self):
        notify(self.sara.pk, K.OFFER, "Offer", url="/offers/1/", email=True)
        notify(self.sara.pk, K.MESSAGE, "No e-mail for this one")
        self.assertEqual(automations.send_pending_emails(), 1)
        self.assertEqual(automations.send_pending_emails(), 0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.sara.email])
        self.assertIn("https://site.test/offers/1/", mail.outbox[0].body)

    def test_failure_is_retried_and_then_given_up(self):
        n = notify(self.sara.pk, K.OFFER, "Offer", email=True)
        with mock.patch.object(automations, "send_mail", side_effect=OSError):
            automations.send_pending_emails()
            n.refresh_from_db()
            self.assertEqual((n.email_status, n.email_attempts), (E.PENDING, 1))
            for _ in range(automations.MAX_EMAIL_ATTEMPTS):
                automations.send_pending_emails()
        n.refresh_from_db()
        self.assertEqual(
            (n.email_status, n.email_attempts), (E.FAILED, automations.MAX_EMAIL_ATTEMPTS)
        )

    def test_blocked_user_gets_no_email(self):
        notify(self.sara.pk, K.OFFER, "Offer", email=True)
        User.objects.filter(pk=self.sara.pk).update(status=User.STATUS_BLOCKED)
        self.assertEqual(automations.send_pending_emails(), 0)

    def test_title_with_line_break_is_a_valid_subject(self):
        notify(self.sara.pk, K.OFFER, "two\nlines", email=True)
        self.assertEqual(automations.send_pending_emails(), 1)


class AutomationTests(MarketplaceTestCase):
    def test_deadline_reminders(self):
        contract = self.sign_contract()  # due in 7 days
        due = contract.due_date

        def run(days_left):
            return automations.remind_deadlines(due - timedelta(days=days_left))

        self.assertEqual(run(4), 0)
        self.assertEqual(run(3), 2)  # both sides
        self.assertEqual(run(3), 0)
        self.assertEqual(run(2), 0)
        self.assertEqual(run(1), 2)
        self.assertEqual(run(0), 0)
        self.assertEqual(run(-1), 0)

    def test_no_reminder_after_delivery(self):
        contract = self.sign_contract()
        submit_delivery(
            self.project.pk, self.sara, title="Work", description="Done",
            result_url="https://example.com", uploaded=None,
        )
        self.assertEqual(automations.remind_deadlines(contract.due_date), 0)

    def test_week_runs_from_saturday_to_friday(self):
        week = (date(2026, 12, 12), date(2026, 12, 19))
        self.assertEqual(automations.last_full_week(date(2026, 12, 19)), week)  # Saturday
        self.assertEqual(automations.last_full_week(date(2026, 12, 25)), week)  # Friday

    def test_weekly_report_goes_to_admins_once(self):
        today = self.project.created_at.date() + timedelta(days=7)
        self.assertEqual(automations.send_weekly_report(today), 1)
        self.assertEqual(automations.send_weekly_report(today), 0)
        report = Notification.objects.get(kind=K.REPORT)
        self.assertEqual(report.user, self.admin)
        self.assertIn("پروژه‌ی جدید: 1", report.body)
        self.assertIn("پیشنهاد جدید: 2", report.body)

    def test_command_runs_every_workflow(self):
        notify(self.sara.pk, K.OFFER, "Offer", email=True)
        out = StringIO()
        call_command("run_automations", stdout=out)
        # Sara's e-mail and the admin's weekly report
        self.assertIn("reports: 1, emails: 2", out.getvalue())
        self.assertEqual(len(mail.outbox), 2)
