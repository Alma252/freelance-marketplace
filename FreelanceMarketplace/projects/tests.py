from django.db import IntegrityError, transaction
from django.urls import reverse

from FreelanceMarketplace.testing import MarketplaceTestCase

from .models import Category, Project, SavedProject, Skill
from .templatetags.market import cover, topic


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

    def test_search_finds_the_skills_of_a_project(self):
        self.shop.skills.add(self.python, Skill.objects.create(name="Python testing"))
        self.assertEqual(self.listed(q="python"), {"Online shop"})
        self.assertEqual(self.client.get(reverse("projects:list"), {"q": "python"}).context["total"], 1)

    def test_front_page_shows_real_numbers_and_only_public_projects(self):
        self.shop.skills.add(self.python)
        self.draft.skills.add(Skill.objects.create(name="Hidden skill"))
        response = self.client.get(reverse("accounts:home"))
        self.assertContains(response, "Online shop")
        self.assertNotContains(response, "Secret draft")
        self.assertEqual([s.name for s in response.context["wanted_skills"]], ["Python"])
        self.assertEqual(response.context["numbers"]["projects"], 2)  # without the draft
        self.assertIsNone(response.context["numbers"]["rating"])

    def test_the_category_decides_the_cover(self):
        for title, name in (
            ("طراحی و توسعه وب", "web"), ("تحلیل داده", "data"), ("طراحی گرافیک", "design"), ("ترجمه", "other"),
        ):
            self.assertEqual(topic(Category(title=title)), name)
        self.assertIn(cover(self.shop), ("images/covers/web.webp", "images/covers/web2.webp"))
        self.assertEqual(cover(self.project), "images/covers/other.webp")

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


class SavedProjectTests(MarketplaceTestCase):
    def save(self, user, project, saved="1", **extra):
        self.client.force_login(user)
        return self.client.post(
            reverse("projects:save", args=[project.pk]), {"saved": saved}, **extra
        )

    def test_save_twice_and_remove(self):
        for _ in range(2):
            response = self.save(self.stranger, self.project, headers={"X-Requested-With": "fetch"})
            self.assertEqual(response.json(), {"saved": True})
        self.assertEqual(SavedProject.objects.filter(user=self.stranger).count(), 1)
        self.assertContains(self.client.get(reverse("projects:saved")), self.project.title)
        self.assertContains(self.client.get(reverse("projects:list")), 'class="mk-heart" aria-pressed="true"')
        self.save(self.stranger, self.project, saved="0")
        self.assertFalse(SavedProject.objects.exists())

    def test_own_hidden_and_admin_are_refused(self):
        draft = self.make_project(self.employer, status=Project.Status.DRAFT)
        self.assertEqual(self.save(self.employer, self.project).status_code, 404)
        self.assertEqual(self.save(self.stranger, draft).status_code, 404)
        self.assertEqual(self.save(self.admin, self.project).status_code, 403)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SavedProject.objects.create(user=self.employer, project=self.project)

    def test_the_list_is_private_and_hides_closed_projects(self):
        self.project.description = "Details of the work"
        self.project.save()
        self.save(self.stranger, self.project)
        self.client.force_login(self.sara)
        self.assertNotContains(self.client.get(reverse("projects:saved")), self.project.title)
        self.sign_contract()
        self.client.force_login(self.stranger)
        page = self.client.get(reverse("projects:saved"))
        self.assertContains(page, "دیگر پیشنهاد نمی‌پذیرد")
        self.assertNotContains(page, "Details of the work")

    def test_return_address_stays_on_this_site(self):
        self.client.force_login(self.stranger)
        url = reverse("projects:save", args=[self.project.pk])
        response = self.client.post(url, {"saved": "1", "next": "https://evil.example/"})
        self.assertRedirects(response, reverse("projects:saved"))
