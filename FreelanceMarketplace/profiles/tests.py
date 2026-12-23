from django.urls import reverse

from FreelanceMarketplace.testing import MarketplaceTestCase
from accounts.models import User
from projects.models import Category, Skill
from reviews.services import submit_review
from workspace.deliveries import approve_delivery, submit_delivery

from .models import Profile
from .search import search


class FreelancerSearchTests(MarketplaceTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.python, cls.react = (Skill.objects.create(name=n) for n in ("Python", "React"))
        cls.sara_profile = cls.make_profile(
            cls.sara, cls.python, cls.react, professional_title="Backend developer", hourly_rate=300
        )
        cls.reza_profile = cls.make_profile(
            cls.reza, cls.python, availability="limited", hourly_rate=100
        )

    @staticmethod
    def make_profile(user, *skills, **fields):
        profile = Profile.objects.create(user=user, **fields)
        profile.skills.set(skills)
        return profile

    def finish_project(self, rating):
        self.sign_contract()
        delivery = submit_delivery(
            self.project.pk, self.sara, title="Work", description="Done",
            result_url="https://example.com", uploaded=None,
        )
        approve_delivery(self.project.pk, delivery.pk)
        submit_review(self.project.pk, self.employer, self.sara, rating, "Good")

    def test_all_chosen_skills_are_required(self):
        self.assertEqual(set(search(skill_ids=[self.python.pk])), {self.sara_profile, self.reza_profile})
        self.assertEqual(
            list(search(skill_ids=[self.python.pk, self.react.pk])), [self.sara_profile]
        )

    def test_text_availability_and_rate(self):
        self.assertEqual(list(search(q="sara backend")), [self.sara_profile])
        self.assertEqual(list(search(availability="limited")), [self.reza_profile])
        self.assertEqual(list(search(max_rate=100)), [self.reza_profile])

    def test_rating_and_completed_projects(self):
        self.finish_project(rating=4)
        first = search()[0]
        self.assertEqual(
            (first, first.rating, first.review_count, first.completed), (self.sara_profile, 4, 1, 1)
        )
        # two skills and one review must not be counted twice
        self.assertEqual(len(search()), 2)

    def test_blocked_and_empty_profiles_are_hidden(self):
        self.make_profile(self.stranger)
        User.objects.filter(pk=self.sara.pk).update(status=User.STATUS_BLOCKED)
        self.assertEqual(list(search()), [self.reza_profile])

    def test_page_ignores_invalid_filters(self):
        url = reverse("profiles:freelancers")
        self.client.force_login(self.employer)
        response = self.client.get(
            url, {"skills": "x", "max_rate": "-5", "sort": "bad", "availability": "bad", "page": "z"}
        )
        self.assertEqual(len(response.context["page"].object_list), 2)
        self.assertEqual(len(self.client.get(url, {"skills": self.react.pk}).context["page"].object_list), 1)

    def test_login_is_required(self):
        self.assertEqual(self.client.get(reverse("profiles:freelancers")).status_code, 302)

    def test_public_profile_shows_completed_projects(self):
        self.finish_project(rating=5)
        self.client.force_login(self.stranger)
        response = self.client.get(reverse("profiles:public", args=[self.sara.pk]))
        self.assertEqual(list(response.context["completed"]), [self.project])
        self.assertContains(response, self.project.title)
        self.assertContains(response, "اطلاعات همکاری")
        self.assertContains(response, "css/profile-public.css")

    def test_public_profile_keeps_the_invite_section_when_invite_is_blocked(self):
        self.client.force_login(self.employer)
        blocked = self.client.get(reverse("profiles:public", args=[self.sara.pk]))
        self.assertContains(blocked, "دعوت به پروژه")
        self.assertContains(blocked, "پیشنهاد فرستاده است")
        self.assertNotContains(blocked, "ارسال دعوت")
        open_profile = self.client.get(reverse("profiles:public", args=[self.stranger.pk]))
        self.assertContains(open_profile, "ارسال دعوت")

    def test_admin_and_blocked_users_have_no_public_profile(self):
        User.objects.filter(pk=self.reza.pk).update(status=User.STATUS_BLOCKED)
        self.client.force_login(self.sara)
        for user in (self.admin, self.reza):
            response = self.client.get(reverse("profiles:public", args=[user.pk]))
            self.assertEqual(response.status_code, 404)

    def test_the_page_lists_real_people_and_filters(self):
        self.client.force_login(self.employer)
        response = self.client.get(reverse("profiles:freelancers"))
        self.assertContains(response, "Backend developer")
        # sara and reza already applied to the only open project, so they cannot be invited
        self.assertNotContains(response, f'href="/users/{self.sara.pk}/#invite"')
        self.make_profile(self.stranger, professional_title="Writer")
        response = self.client.get(reverse("profiles:freelancers"))
        self.assertContains(response, "دعوت به همکاری")
        self.assertContains(response, f'href="/users/{self.stranger.pk}/#invite"')
        self.assertIsNone(response.context["featured"])  # nobody has a review yet
        web = Category.objects.create(title="Web")
        self.project.categories.add(web)
        self.project.skills.add(self.react)
        only = self.client.get(reverse("profiles:freelancers"), {"category": web.pk})
        self.assertEqual(list(only.context["page"].object_list), [self.sara_profile])

    def test_the_best_rated_freelancer_is_featured(self):
        self.finish_project(rating=5)
        self.client.force_login(self.employer)
        page = self.client.get(reverse("profiles:freelancers"))
        self.assertEqual(page.context["featured"], self.sara_profile)
        self.assertContains(page, "بالاترین امتیاز")
        # a search hides the featured card, the person is just one of the results
        found = self.client.get(reverse("profiles:freelancers"), {"q": "sara"})
        self.assertIsNone(found.context["featured"])


class ProfileEditorTests(MarketplaceTestCase):
    def test_the_editor_shows_the_real_completion_and_keeps_the_form(self):
        self.client.force_login(self.sara)
        page = self.client.get(reverse("profiles:me"))
        self.assertContains(page, "پروفایل حرفه‌ای")
        self.assertContains(page, 'name="first_name"')
        self.assertContains(page, 'id="avatar-remove-form"')
        self.assertContains(page, "چک‌لیست پروفایل")
        self.assertEqual(page.context["completion"]["percent"], 0)
        self.assertContains(page, 'href="/profile/" aria-current="page"')

    def test_every_page_loads_the_shared_header_stylesheet(self):
        self.client.force_login(self.employer)
        for name in ("projects:list", "profiles:me", "wallet:detail", "accounts:login"):
            if name == "accounts:login":
                self.client.logout()
            self.assertContains(self.client.get(reverse(name)), "css/header.css")
