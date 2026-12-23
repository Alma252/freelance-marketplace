"""The model is always replaced by a fake, so the tests need no network and no Ollama."""
import json
from io import BytesIO
from unittest import mock
from urllib.error import HTTPError, URLError

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from FreelanceMarketplace.testing import MarketplaceTestCase
from profiles.models import Profile
from projects.models import Category, Project, Skill

from . import client, services
from .client import AIError
from .context import matching_projects
from .models import AIConversation, AIMessage
from .templatetags.assistant_text import ai_text

T = AIMessage.Task
DRAFT = {
    "title": "فروشگاه اینترنتی", "description": "یک فروشگاه برای پوشاک",
    "categories": ["AI test category", "Invented"], "skills": ["ai test django", "Invented"],
    "pricing_type": "fixed", "budget": 20000000, "questions": ["چند محصول دارید؟"],
}


class AssistantTestCase(MarketplaceTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.category = Category.objects.create(title="AI test category")
        cls.django = Skill.objects.create(name="AI test Django")
        cls.react = Skill.objects.create(name="AI test React")

    def setUp(self):
        cache.clear()  # the rate limiter counts in the cache
        patcher = mock.patch("assistant.client.complete", return_value="پاسخ آزمایشی")
        self.model = patcher.start()
        self.addCleanup(patcher.stop)

    def sent(self):
        """Everything the model received in the last call, as one string."""
        return "\n".join(m["content"] for m in self.model.call_args.args[0])

    def post(self, user, **data):
        self.client.force_login(user)
        return self.client.post(
            reverse("assistant:ask"), {"task": "chat", **data},
            headers={"X-Requested-With": "fetch"},
        )

    def make_draft(self, user, **changes):
        self.model.return_value = json.dumps({**DRAFT, **changes})
        return services.ask(user, task=T.DRAFT, text="یک فروشگاه می‌خواهم")[1]


class ConversationTests(AssistantTestCase):
    def test_answer_is_stored_and_history_is_sent_along(self):
        first = self.post(self.sara, text="سلام، من سارا هستم").json()
        self.assertIn("پاسخ آزمایشی", first["html"])
        self.post(self.sara, text="اسم من چه بود؟", conversation=first["conversation"])
        self.assertIn("سلام، من سارا هستم", self.sent())
        conversation = AIConversation.objects.get(user=self.sara)
        self.assertEqual(conversation.messages.count(), 4)
        page = self.client.get(first["url"])
        self.assertContains(page, "اسم من چه بود؟")

    def test_failure_stores_nothing(self):
        self.model.side_effect = AIError("در دسترس نیست")
        response = self.post(self.sara, text="سلام")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"], "در دسترس نیست")
        self.assertFalse(AIConversation.objects.exists())

    def test_form_works_without_javascript(self):
        self.client.force_login(self.sara)
        response = self.client.post(
            reverse("assistant:ask"), {"task": "chat", "text": "سلام"}, follow=True
        )
        self.assertContains(response, "پاسخ آزمایشی")

    def test_empty_message_and_missing_project_are_refused(self):
        self.assertEqual(self.post(self.sara, text="  ").status_code, 422)
        self.assertEqual(self.post(self.sara, task="analyze").status_code, 422)
        self.model.assert_not_called()

    def test_conversation_is_private(self):
        pk = self.post(self.sara, text="خصوصی").json()["conversation"]
        self.assertEqual(self.post(self.reza, text="x", conversation=pk).status_code, 404)
        self.assertEqual(self.client.get(reverse("assistant:chat", args=[pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("assistant:delete", args=[pk])).status_code, 404)
        self.client.force_login(self.sara)
        self.client.post(reverse("assistant:delete", args=[pk]))
        self.assertFalse(AIConversation.objects.filter(pk=pk).exists())

    def test_anonymous_and_admin_have_no_access(self):
        self.assertEqual(self.client.get(reverse("assistant:new")).status_code, 302)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("assistant:new")).status_code, 403)
        self.assertEqual(self.post(self.admin, text="سلام").status_code, 403)

    def test_rate_limit(self):
        for _ in range(20):
            self.assertEqual(self.post(self.sara, text="سلام").status_code, 200)
        self.assertEqual(self.post(self.sara, text="سلام").status_code, 429)
        self.assertEqual(self.post(self.reza, text="سلام").status_code, 200)


class EmployerTaskTests(AssistantTestCase):
    def test_draft_keeps_only_names_of_the_catalogue(self):
        data = self.make_draft(self.employer).data
        self.assertEqual(data["categories"], ["AI test category"])
        self.assertEqual(data["skills"], ["AI test Django"])

    def test_unusable_answers_are_refused(self):
        for answer in ("no json", "[1, 2]", "{}", '{"title": "x"'):
            with self.subTest(answer=answer), self.assertRaises(AIError):
                self.model.return_value = answer
                services.ask(self.employer, task=T.DRAFT, text="پروژه")

    def test_impossible_budget_is_left_for_the_user(self):
        for budget in (-5, "unknown", 10**15, None):
            with self.subTest(budget=budget):
                self.assertEqual(self.make_draft(self.employer, budget=budget).data["budget"], 0)

    def test_draft_fills_the_project_form_but_creates_nothing(self):
        before = Project.objects.count()
        draft = self.make_draft(self.employer)
        self.client.force_login(self.employer)
        page = self.client.get(reverse("projects:create"), {"ai": draft.pk})
        self.assertEqual(page.context["form"]["title"].value(), DRAFT["title"])
        self.assertContains(page, DRAFT["description"])
        self.assertContains(page, f'value="{self.django.pk}"')
        self.assertEqual(Project.objects.count(), before)

    def test_form_text_has_no_markdown_and_draft_has_no_project(self):
        self.model.return_value = json.dumps({**DRAFT, "description": "## هدف\n**فروش** آنلاین"})
        response = self.post(self.employer, task="draft", text="x", project=self.project.pk)
        self.assertEqual(response.status_code, 200)
        draft = AIMessage.objects.get(role="assistant")
        self.assertIsNone(draft.project)
        initial = services.project_initial(self.employer, draft.pk)
        self.assertEqual(initial["description"], "هدف\nفروش آنلاین")

    def test_draft_of_someone_else_is_ignored(self):
        draft = self.make_draft(self.employer)
        self.client.force_login(self.sara)
        for pk in (draft.pk, "²", "x", "9" * 30):
            page = self.client.get(reverse("projects:create"), {"ai": pk})
            self.assertEqual(page.context["form"].initial, {})


class FreelancerTaskTests(AssistantTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        profile = Profile.objects.create(user=cls.stranger, professional_title="Backend")
        profile.skills.add(cls.django)
        cls.match = cls.make_project(cls.employer, title="Matching project")
        cls.match.skills.add(cls.django, cls.react)
        cls.other = cls.make_project(cls.employer, title="Unrelated project")
        cls.other.skills.add(cls.react)

    def test_only_open_matching_projects_are_suggested(self):
        draft = self.make_project(self.employer, title="Hidden", status=Project.Status.DRAFT)
        own = self.make_project(self.stranger, title="Own")
        applied = self.make_project(self.employer, title="Applied")
        self.make_proposal(applied, self.stranger)
        for project in (draft, own, applied):
            project.skills.add(self.django)
        found = matching_projects(self.stranger)
        self.assertEqual(found, [self.match])
        self.assertEqual(found[0].matched_skills, ["AI test Django"])

    def test_suggestion_shows_cards_of_real_projects(self):
        html = self.post(self.stranger, task="suggest").json()["html"]
        self.assertIn(reverse("projects:detail", args=[self.match.pk]), html)
        self.assertNotIn("Unrelated project", self.sent())

    def test_without_a_match_the_model_is_not_called(self):
        self.post(self.reza, task="suggest")
        self.model.assert_not_called()

    def test_analysis_gets_the_project_but_no_contact_data(self):
        self.stranger.phone = "09121112233"
        self.stranger.save()
        self.post(self.stranger, task="analyze", project=self.match.pk)
        sent = self.sent()
        self.assertIn("Matching project", sent)
        self.assertIn("Backend", sent)
        for private in (self.stranger.email, self.employer.email, "9121112233"):
            self.assertNotIn(private, sent)

    def test_hidden_project_cannot_be_read_through_the_assistant(self):
        hidden = self.make_project(self.employer, status=Project.Status.DRAFT)
        response = self.post(self.stranger, task="analyze", project=hidden.pk)
        self.assertEqual(response.status_code, 404)
        self.model.assert_not_called()

    def test_proposal_text_fills_only_the_form_of_that_project(self):
        html = self.post(self.stranger, task="proposal", project=self.match.pk).json()["html"]
        answer = AIMessage.objects.get(role="assistant", task="proposal")
        url = reverse("proposals:submit", args=[self.match.pk])
        self.assertIn(f"{url}?ai={answer.pk}", html)
        self.assertContains(self.client.get(url, {"ai": answer.pk}), "پاسخ آزمایشی")
        other = self.client.get(
            reverse("proposals:submit", args=[self.other.pk]), {"ai": answer.pk}
        )
        self.assertNotContains(other, "پاسخ آزمایشی")

    def test_project_page_links_to_the_assistant(self):
        self.client.force_login(self.stranger)
        page = self.client.get(reverse("projects:detail", args=[self.match.pk]))
        self.assertContains(page, f"?task=analyze&amp;project={self.match.pk}")


class AnswerTextTests(SimpleTestCase):
    def test_html_of_the_model_is_escaped(self):
        html = ai_text("**مهم** <script>alert(1)</script>\n- یک\n- دو\nپایان")
        self.assertNotIn("<script>", html)
        self.assertIn("<strong>مهم</strong>", html)
        self.assertIn("<ul><li>یک</li><li>دو</li></ul><p>پایان</p>", html)


@override_settings(AI_BASE_URL="http://ai.test/v1", AI_API_KEY="secret", AI_MODEL="m",
                   AI_DISABLE_THINKING=False)
class ClientTests(SimpleTestCase):
    MESSAGES = [{"role": "user", "content": "سلام"}]

    def complete(self, *, content=None, error=None, schema=None, finish_reason="stop"):
        choice = {"message": {"content": content}, "finish_reason": finish_reason}
        body = json.dumps({"choices": [choice]}).encode()
        with mock.patch(
            "assistant.client.urlopen", side_effect=error, return_value=BytesIO(body)
        ) as self.urlopen:
            return client.complete(self.MESSAGES, schema)

    def test_request_and_answer(self):
        self.assertEqual(self.complete(content="<think>...</think> درود", schema={"a": 1}), "درود")
        request = self.urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "http://ai.test/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        sent = json.loads(request.data)
        self.assertEqual(sent["messages"], self.MESSAGES)
        self.assertEqual(sent["response_format"]["json_schema"]["schema"], {"a": 1})

    def test_failures_become_readable_messages(self):
        quota = HTTPError("http://ai.test", 429, "quota", {}, BytesIO(b"secret detail"))
        for error in (quota, URLError("refused"), TimeoutError()):
            with self.subTest(error=error), self.assertLogs("assistant.client", "ERROR"):
                with self.assertRaises(AIError) as caught:
                    self.complete(error=error)
                self.assertNotIn("secret", str(caught.exception))
        with self.assertRaises(AIError):
            self.complete(content="")

    def test_thinking_can_be_switched_off(self):
        self.complete(content="x")
        self.assertNotIn("chat_template_kwargs", json.loads(self.urlopen.call_args.args[0].data))
        with override_settings(AI_DISABLE_THINKING=True):
            self.complete(content="x")
        sent = json.loads(self.urlopen.call_args.args[0].data)
        self.assertEqual(sent["chat_template_kwargs"], {"enable_thinking": False})

    def test_answer_that_was_cut_off_is_refused(self):
        with self.assertLogs("assistant.client", "WARNING"), self.assertRaises(AIError):
            self.complete(content="نیمه", finish_reason="length")

    @override_settings(AI_BASE_URL="")
    def test_switched_off(self):
        with self.assertRaises(AIError):
            self.complete(content="x")
