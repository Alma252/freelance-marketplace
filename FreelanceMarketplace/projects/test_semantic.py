"""Semantic search with a fake embedding model (no network in tests)."""
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from assistant.client import AIError
from FreelanceMarketplace.testing import MarketplaceTestCase
from notifications.automations import index_projects

from . import semantic
from .models import Project, ProjectEmbedding

# the fake model: one direction per topic, so synonyms end up close to each other
TOPICS = (
    ("فروشگاه", "کالا", "فروش"),
    ("موبایل", "گوشی", "اندروید"),
    ("لوگو", "گرافیست"),
)


def fake_embed(texts):
    """A text without a known topic gets a zero vector: similar to nothing."""
    return [[float(any(word in text for word in words)) for words in TOPICS] for text in texts]


@override_settings(AI_BASE_URL="http://ai.test/v1", AI_EMBED_MODEL="fake")
class SemanticSearchTests(MarketplaceTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.shop = cls.make_project(cls.employer, title="فروشگاه صنایع دستی")
        cls.app = cls.make_project(cls.employer, title="برنامه‌ی موبایل", budget=5000)
        cls.draft = cls.make_project(
            cls.employer, title="فروشگاه پیش‌نویس", status=Project.Status.DRAFT
        )

    def setUp(self):
        cache.clear()
        patcher = mock.patch("assistant.client.embed", side_effect=fake_embed)
        self.embed = patcher.start()
        self.addCleanup(patcher.stop)
        self.client.force_login(self.sara)

    def search(self, q, **params):
        return self.client.get(reverse("projects:list"), {"q": q, "mode": "semantic", **params})

    def found(self, response):
        return [p.pk for p in response.context["page"]]

    def test_finds_by_meaning_without_the_same_words(self):
        response = self.search("سایتی برای عرضه‌ی کالا")
        self.assertEqual(self.found(response), [self.shop.pk])  # not the draft
        self.assertContains(response, "مرتب‌شده بر اساس ارتباط")
        # the normal search needs the words themselves
        plain = self.client.get(reverse("projects:list"), {"q": "سایتی برای عرضه‌ی کالا"})
        self.assertEqual(self.found(plain), [])
        self.assertFalse(ProjectEmbedding.objects.filter(project=self.draft).exists())

    def test_other_filters_still_apply(self):
        self.assertEqual(self.found(self.search("گوشی")), [self.app.pk])
        self.assertEqual(self.found(self.search("گوشی", budget_max="2000")), [])

    def test_unrelated_query_finds_nothing(self):
        self.assertEqual(self.found(self.search("لوله‌کشی ساختمان")), [])

    def test_only_new_or_changed_projects_are_indexed_again(self):
        public = Project.objects.public()
        self.assertEqual(semantic.index(public, 100), public.count())
        self.assertEqual(semantic.index(public, 100), 0)
        Project.objects.filter(pk=self.shop.pk).update(description="متن تازه")
        self.assertEqual(index_projects(), 1)

    def test_falls_back_to_text_search_when_the_model_is_down(self):
        self.embed.side_effect = AIError("جست‌وجوی معنایی الان در دسترس نیست.")
        response = self.search("موبایل")
        self.assertEqual(self.found(response), [self.app.pk])
        self.assertContains(response, "نتیجه‌ی جست‌وجوی متنی")

    def test_new_queries_are_limited_per_user(self):
        with mock.patch.object(semantic, "QUERY_LIMIT", 1):
            self.search("گوشی")
            self.assertNotContains(self.search("گوشی"), "search-notice")  # cached
            self.assertContains(self.search("کالا"), "search-notice")

    @override_settings(AI_EMBED_MODEL="")
    def test_switched_off_without_a_model(self):
        response = self.search("گوشی")
        self.assertNotContains(response, 'id="semantic"')
        self.assertEqual(index_projects(), 0)
        self.embed.assert_not_called()
