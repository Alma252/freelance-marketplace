from django.urls import reverse

from FreelanceMarketplace.testing import MarketplaceTestCase

from .models import Category, Project, Skill


class ProjectTests(MarketplaceTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.web = Category.objects.create(title="Web")
        cls.python = Skill.objects.create(name="Python")
        cls.shop = cls.make_project(cls.employer, title="Online shop", budget=5000)
        cls.shop.categories.add(cls.web)
        cls.draft = cls.make_project(cls.employer, title="Secret draft", status="draft")

    def data(self, **changes):
        return {
            "title": "New project", "description": "Text", "pricing_type": "fixed",
            "budget": "1000", "categories": [self.web.pk], "skills": [self.python.pk],
            "action": "publish", **changes,
        }

    def listed(self, **params):
        self.client.force_login(self.stranger)
        response = self.client.get(reverse("projects:list"), params)
        return {p.title for p in response.context["page"].object_list}

    def test_search_and_filters(self):
        self.assertEqual(self.listed(), {"Online shop", "Test project"})
        self.assertEqual(self.listed(q="SHOP"), {"Online shop"})
        self.assertEqual(self.listed(category=self.web.pk), {"Online shop"})
        self.assertEqual(self.listed(budget_max="2000"), {"Test project"})
        self.assertEqual(self.listed(pricing="hourly"), set())
        self.assertEqual(self.listed(category="x", budget_min="abc"), {"Online shop", "Test project"})

    def test_create_as_draft_or_published(self):
        self.client.force_login(self.stranger)
        for action, status in (("draft", "draft"), ("publish", "open")):
            self.client.post(reverse("projects:create"), self.data(title=action, action=action))
            self.assertEqual(Project.objects.get(title=action).status, status)

    def test_invalid_projects_are_refused(self):
        self.client.force_login(self.stranger)
        for changes in ({"budget": "0"}, {"title": "  "}, {"categories": []}, {"skills": []}):
            with self.subTest(changes=changes):
                response = self.client.post(reverse("projects:create"), self.data(**changes))
                self.assertEqual(response.status_code, 200)
        self.assertFalse(Project.objects.filter(employer=self.stranger).exists())

    def test_drafts_are_private(self):
        url = reverse("projects:detail", args=[self.draft.pk])
        for user, status in ((self.stranger, 404), (self.employer, 200)):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, status)

    def test_only_the_owner_changes_a_project(self):
        self.client.force_login(self.stranger)
        for name in ("edit", "publish", "cancel"):
            response = self.client.post(reverse(f"projects:{name}", args=[self.draft.pk]), self.data())
            self.assertEqual(response.status_code, 404)
        self.draft.refresh_from_db()
        self.assertEqual((self.draft.title, self.draft.status), ("Secret draft", "draft"))

    def test_running_project_cannot_be_edited(self):
        self.sign_contract()
        self.client.force_login(self.employer)
        self.client.post(reverse("projects:edit", args=[self.project.pk]), self.data())
        self.project.refresh_from_db()
        self.assertEqual(self.project.title, "Test project")

    def test_admin_cannot_create_a_project(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("projects:create")).status_code, 403)
