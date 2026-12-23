from django.db import IntegrityError, transaction
from django.urls import reverse

from FreelanceMarketplace.testing import MarketplaceTestCase

from .models import Category, Project, SavedProject, Skill
from .insights import budget_position, skill_match, similar_projects
from .templatetags.market import cover, topic

from profiles.models import Profile
from proposals.models import Proposal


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


class ProjectPageTests(MarketplaceTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.web = Category.objects.create(title="Web")
        cls.python = Skill.objects.create(name="Python")
        cls.sql = Skill.objects.create(name="SQL")
        cls.project.categories.add(cls.web)
        cls.project.skills.add(cls.python, cls.sql)

    def page(self, user, project=None):
        self.client.force_login(user)
        return self.client.get(reverse("projects:detail", args=[(project or self.project).pk]))

    def test_a_visitor_sees_the_action_and_real_numbers(self):
        self.sara_proposal.status = Proposal.Status.WITHDRAWN
        self.sara_proposal.save()
        response = self.page(self.stranger)
        self.assertContains(response, "ارسال پیشنهاد")
        self.assertContains(response, "?task=analyze&amp;project=%d" % self.project.pk)
        self.assertEqual(response.context["proposal_count"], 1)  # the withdrawn one does not count
        self.assertEqual(response.context["stage"], 0)

    def test_every_state_of_the_page(self):
        Proposal.objects.filter(project=self.project, freelancer=self.sara).update(status="accepted")
        self.project.status = Project.Status.IN_PROGRESS
        self.project.save()
        self.assertContains(self.page(self.employer), "ورود به فضای کاری")
        self.assertContains(self.page(self.sara), "ورود به فضای کاری")
        self.assertNotContains(self.page(self.reza), "ارسال پیشنهاد")
        self.assertContains(self.page(self.admin), "به عنوان مدیر")
        self.assertEqual(self.page(self.employer).context["stage"], 1)

    def test_the_owner_sees_management_but_no_apply(self):
        response = self.page(self.employer)
        self.assertContains(response, "بررسی پیشنهادها")
        self.assertContains(response, "ویرایش پروژه")
        self.assertNotContains(response, "ارسال پیشنهاد")
        self.assertNotContains(response, "گزارش تخلف")

    def test_skill_match_compares_with_the_profile(self):
        self.assertIsNone(skill_match(self.project, self.stranger))  # no profile, nothing to compare
        profile = Profile.objects.create(user=self.stranger)
        self.assertIsNone(skill_match(self.project, self.stranger))  # profile without skills
        profile.skills.add(self.python)
        match = skill_match(self.project, self.stranger)
        self.assertEqual((match["count"], match["total"], match["percent"]), (1, 2, 50))
        self.assertEqual(match["ids"], {self.python.pk})
        self.assertContains(self.page(self.stranger), "is-mine")

    def test_budget_is_compared_with_other_open_projects_of_the_category(self):
        self.assertIsNone(budget_position(self.project))
        for budget in (900, 1100):
            other = self.make_project(self.employer, budget=budget)
            other.categories.add(self.web)
        found = budget_position(self.project)
        self.assertEqual((found["count"], found["low"], found["high"], found["label"]), (2, 900, 1100, "نزدیک به"))
        hourly = self.make_project(self.employer, pricing_type="hourly", budget=30)
        hourly.categories.add(self.web)
        self.assertEqual(budget_position(self.project)["count"], 2)  # other payment type does not count

    def test_similar_projects_share_a_skill_and_hide_the_rest(self):
        close = self.make_project(self.employer, title="Close")
        close.skills.add(self.python)
        self.make_project(self.employer, title="Unrelated")
        own = self.make_project(self.stranger, title="My own")
        own.skills.add(self.python)
        cancelled = self.make_project(self.employer, title="Cancelled")
        cancelled.skills.add(self.python)
        Project.objects.filter(pk=cancelled.pk).update(status=Project.Status.CANCELLED)
        self.assertEqual([p.title for p in similar_projects(self.project, self.stranger)], ["Close"])
