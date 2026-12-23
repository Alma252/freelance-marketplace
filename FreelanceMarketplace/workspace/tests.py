from django.urls import reverse

from FreelanceMarketplace.testing import MarketplaceTestCase
from projects.models import Project
from proposals import services
from proposals.models import Proposal

from .conversations import MessagingError, send_message
from .models import Conversation, Message
from .deliveries import submit_delivery
from .services import incoming_unread, unread_by_project


class ConversationTests(MarketplaceTestCase):
    def setUp(self):
        self.conversation = services.start_conversation(self.sara_proposal.pk)
        self.url = reverse("workspace:conversation", args=[self.conversation.pk])
        self.send_url = reverse("workspace:conversation_send", args=[self.conversation.pk])

    def test_employer_starts_a_conversation_once(self):
        self.client.force_login(self.employer)
        start = reverse("proposals:conversation_start", args=[self.reza_proposal.pk])
        self.client.post(start)
        self.client.post(start)
        self.assertEqual(
            Conversation.objects.filter(project=self.project, freelancer=self.reza).count(), 1
        )

    def test_talking_changes_neither_project_nor_proposals(self):
        other = services.start_conversation(self.reza_proposal.pk)
        send_message(self.conversation, self.employer, "Interview?")
        send_message(self.conversation, self.sara, "Sure")
        send_message(other, self.employer, "Interview?")
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, Project.Status.OPEN)
        self.assertEqual(
            Proposal.objects.filter(
                project=self.project, status=Proposal.Status.PENDING
            ).count(),
            2,
        )

    def test_only_participants_have_access(self):
        for user, code in (
            (self.employer, 200), (self.sara, 200),
            (self.reza, 403), (self.stranger, 403), (self.admin, 403),
        ):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, code, user)
        self.client.post(self.send_url, {"body": "intruder"})  # still the admin
        self.assertFalse(Message.objects.exists())

    def test_anonymous_user_is_sent_to_login(self):
        self.client.logout()
        self.assertIn(reverse("accounts:login"), self.client.get(self.url)["Location"])

    def test_unread_count_and_reading(self):
        self.client.force_login(self.employer)
        self.client.post(self.send_url, {"body": "Hello Sara"})
        self.assertEqual(incoming_unread(self.sara).count(), 1)
        self.assertEqual(incoming_unread(self.employer).count(), 0)

        self.client.force_login(self.sara)
        page = self.client.get(reverse("workspace:conversations"))
        self.assertEqual([c.unread for c in page.context["conversations"]], [1])
        self.assertContains(page, "Hello Sara")
        self.client.get(self.url)
        self.assertEqual(incoming_unread(self.sara).count(), 0)

    def test_empty_conversation_is_hidden_from_the_freelancer(self):
        url = reverse("workspace:conversations")
        self.client.force_login(self.sara)
        self.assertEqual(self.client.get(url).context["conversations"], [])
        self.client.force_login(self.employer)
        self.assertEqual(len(self.client.get(url).context["conversations"]), 1)

    def test_blank_message_is_refused(self):
        self.client.force_login(self.sara)
        self.client.post(self.send_url, {"body": "   "})
        self.assertFalse(Message.objects.exists())

    def test_rejected_freelancer_can_read_but_not_write(self):
        send_message(self.conversation, self.employer, "Hello")
        services.reject_proposal(self.sara_proposal.pk)
        with self.assertRaises(MessagingError):
            send_message(self.conversation, self.sara, "Why?")
        self.client.force_login(self.sara)
        self.assertContains(self.client.get(self.url), "Hello")


class WorkspaceTests(MarketplaceTestCase):
    def test_no_workspace_before_the_contract(self):
        url = reverse("workspace:detail", args=[self.project.pk])
        self.client.force_login(self.employer)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.sara)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_workspace_continues_the_same_conversation(self):
        conversation = services.start_conversation(self.sara_proposal.pk)
        other = services.start_conversation(self.reza_proposal.pk)
        send_message(conversation, self.employer, "Before the contract")
        send_message(other, self.reza, "Private talk with Reza")
        self.sign_contract()

        self.client.force_login(self.sara)
        url = reverse("workspace:detail", args=[self.project.pk])
        page = self.client.get(url)
        self.assertContains(page, "Before the contract")
        self.assertContains(page, "Agreed terms")
        self.assertNotContains(page, "Private talk with Reza")

        self.client.post(
            reverse("workspace:message_send", args=[self.project.pk]), {"body": "During"}
        )
        self.assertEqual(conversation.messages.count(), 2)
        # Reza's old message does not count as a workspace message
        self.assertEqual(unread_by_project(self.employer), {self.project.pk: 1})

    def test_outsiders_cannot_enter_the_workspace(self):
        self.sign_contract()
        url = reverse("workspace:detail", args=[self.project.pk])
        for user in (self.reza, self.stranger, self.admin):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, 403, user)


class ReviewRuleTests(MarketplaceTestCase):
    def test_no_review_before_completion(self):
        from reviews.models import Review

        self.sign_contract()
        self.client.force_login(self.employer)
        self.client.post(
            reverse("reviews:submit", args=[self.project.pk]),
            {"rating": "5", "comment": "Great"},
        )
        self.assertFalse(Review.objects.exists())


class PageTests(MarketplaceTestCase):
    def test_pages_render_during_hiring_and_after_the_contract(self):
        self.make_offer(self.sara_proposal)
        self.client.force_login(self.sara)
        self.assertContains(self.client.get(reverse("proposals:mine")), "بررسی قرارداد")

        services.withdraw_offer(self.sara_proposal.offers.get().pk)
        self.sign_contract()
        for user in (self.employer, self.sara):
            self.client.force_login(user)
            for name in ("workspace:list", "workspace:conversations", "proposals:mine", "projects:mine"):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.client.force_login(self.employer)
        url = reverse("proposals:review", args=[self.project.pk])
        self.assertContains(self.client.get(url), "ورود به فضای کاری")


class WorkspaceListTests(MarketplaceTestCase):
    def test_the_list_shows_the_partner_and_whose_turn_it_is(self):
        self.sign_contract()
        self.client.force_login(self.employer)
        page = self.client.get(reverse("workspace:list"))
        self.assertContains(page, self.sara.get_full_name())
        self.assertEqual(page.context["counts"], {"all": 1, "active": 1, "turn": 0, "done": 0, "unread": 0})
        self.client.force_login(self.sara)
        card = self.client.get(reverse("workspace:list")).context["projects"][0]
        self.assertTrue(card.my_turn)  # the freelancer has to do the work
        self.assertEqual(card.partner, self.employer)

    def test_a_delivery_moves_the_turn_to_the_employer(self):
        self.sign_contract()
        submit_delivery(self.project.pk, self.sara, title="Work", description="Done",
                        result_url="https://example.com", uploaded=None)
        self.client.force_login(self.employer)
        page = self.client.get(reverse("workspace:list"))
        self.assertEqual(page.context["counts"]["turn"], 1)
        self.assertContains(page, "تحویل کار منتظر بررسی شماست")

    def test_someone_without_a_contract_sees_the_empty_state(self):
        self.client.force_login(self.stranger)
        self.assertContains(self.client.get(reverse("workspace:list")), "هنوز فضای کاری‌ای ندارید")
