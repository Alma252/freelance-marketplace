from datetime import date, timedelta

from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from FreelanceMarketplace.testing import MarketplaceTestCase
from accounts.models import User, UserStatusChange
from accounts.services import AccountError, set_user_status
from notifications.models import Notification
from profiles.models import Profile
from projects.models import Category, Project, Skill
from proposals.models import Proposal
from reports.models import Report
from reports.services import ReportError, close_report, file_report

from . import stats
from .catalog import KINDS
from .urls import urlpatterns


class PanelTestCase(MarketplaceTestCase):
    def setUp(self):
        self.client.force_login(self.admin)

    def report(self, **target):
        target = target or {"project": self.project}
        return file_report(self.sara, reason="fraud", description="Asks for money", **target)


class AccessTests(PanelTestCase):
    def urls(self):
        """Every URL of the panel, so a new page cannot be forgotten."""
        report = self.report()
        values = {"kind": "skills", "pk": report.pk, "delivery_id": 1}
        for pattern in urlpatterns:
            names = pattern.pattern.converters
            yield reverse(f"panel:{pattern.name}", kwargs={n: values[n] for n in names})

    def test_every_page_refuses_ordinary_users_and_visitors(self):
        for url in self.urls():
            with self.subTest(url=url):
                self.client.force_login(self.employer)
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url).status_code, 403)
                self.client.logout()
                self.assertRedirects(
                    self.client.get(url), f"{reverse('accounts:login')}?next={url}",
                    fetch_redirect_response=False,
                )

    def test_admin_lands_on_the_panel(self):
        response = self.client.get(reverse("accounts:home"))
        self.assertRedirects(response, reverse("panel:dashboard"))

    def test_admin_pages_open(self):
        report = self.report()
        for name, args in (
            ("dashboard", []), ("users", []), ("user", [self.sara.pk]), ("user", [self.admin.pk]),
            ("catalog", ["categories"]), ("catalog", ["skills"]),
            ("reports", []), ("report", [report.pk]),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f"panel:{name}", args=args)).status_code, 200)


class UserManagementTests(PanelTestCase):
    def set_status(self, user, status, reason="Fraud"):
        return self.client.post(
            reverse("panel:user_status", args=[user.pk]), {"status": status, "reason": reason}
        )

    def test_search_by_name_and_filter_by_status(self):
        url = reverse("panel:users")
        found = self.client.get(url, {"q": "sara test"}).context["page"].object_list
        self.assertEqual(list(found), [self.sara])
        found = self.client.get(url, {"status": "blocked"}).context["page"].object_list
        self.assertEqual(list(found), [])

    def test_blocked_user_is_signed_out_and_the_change_is_recorded(self):
        browser = self.client_class()
        browser.force_login(self.sara)
        self.assertEqual(browser.get(reverse("projects:list")).status_code, 200)
        self.set_status(self.sara, "blocked")
        self.assertEqual(browser.get(reverse("projects:list")).status_code, 302)
        change = UserStatusChange.objects.get(user=self.sara)
        self.assertEqual(
            (change.admin, change.old_status, change.new_status, change.reason),
            (self.admin, "active", "blocked", "Fraud"),
        )

    def test_reactivated_user_can_enter_again(self):
        self.set_status(self.sara, "inactive")
        self.set_status(self.sara, "active", reason="")
        self.client.force_login(self.sara)
        self.assertEqual(self.client.get(reverse("projects:list")).status_code, 200)

    def test_refused_changes(self):
        for user, status, reason in (
            (self.sara, "blocked", " "), (self.sara, "active", ""),
            (self.sara, "deleted", "x"), (self.admin, "blocked", "x"),
        ):
            with self.subTest(status=status), self.assertRaises(AccountError):
                set_user_status(user.pk, self.admin, status, reason)
        self.assertFalse(UserStatusChange.objects.exists())

    def test_projects_of_a_blocked_employer_are_hidden(self):
        self.set_status(self.employer, "blocked")
        self.client.force_login(self.stranger)
        self.assertNotContains(self.client.get(reverse("projects:list")), self.project.title)
        for name in ("projects:detail", "proposals:submit"):
            self.assertEqual(self.client.get(reverse(name, args=[self.project.pk])).status_code, 404)

    def test_history_cannot_be_changed(self):
        self.set_status(self.sara, "blocked")
        with self.assertRaises(DatabaseError), transaction.atomic():
            UserStatusChange.objects.update(reason="other")
        with self.assertRaises(DatabaseError), transaction.atomic():
            UserStatusChange.objects.all().delete()


class CatalogTests(PanelTestCase):
    def post(self, page, *args, **data):
        return self.client.post(reverse(f"panel:{page}", args=args), data)

    def test_add_and_rename(self):
        self.post("catalog_add", "categories", name="  Web   design ")
        category = Category.objects.get(title="Web design")
        self.post("catalog_rename", "categories", category.pk, name="Design")
        category.refresh_from_db()
        self.assertEqual(category.title, "Design")

    def test_duplicate_blank_and_long_names_are_refused(self):
        self.post("catalog_add", "skills", name="Django")
        for name in ("django", "   ", "x" * 101):
            self.post("catalog_add", "skills", name=name)
        self.assertEqual(Skill.objects.count(), 1)

    def test_used_items_are_kept(self):
        used, profile_skill, unused = (Skill.objects.create(name=n) for n in "abc")
        self.project.skills.add(used)
        Profile.objects.create(user=self.sara).skills.add(profile_skill)
        for skill in (used, profile_skill, unused):
            self.post("catalog_delete", "skills", skill.pk)
        self.assertEqual(list(Skill.objects.all()), [used, profile_skill])
        self.assertEqual(self.project.skills.count(), 1)

    def test_usage_counts_projects_and_profiles(self):
        skill = Skill.objects.create(name="a")
        self.project.skills.add(skill)
        self.make_project(self.employer).skills.add(skill)
        Profile.objects.create(user=self.sara).skills.add(skill)
        self.assertEqual(KINDS["skills"].with_usage().get().uses, 3)

    def test_unknown_kind(self):
        self.assertEqual(self.client.get(reverse("panel:catalog", args=["users"])).status_code, 404)


class ReportTests(PanelTestCase):
    def test_user_reports_a_project_and_admins_are_notified(self):
        self.client.force_login(self.stranger)
        self.client.post(
            reverse("reports:project", args=[self.project.pk]),
            {"reason": "spam", "description": "Not a real project"},
        )
        report = Report.objects.get()
        self.assertEqual((report.reporter, report.accused), (self.stranger, self.employer))
        self.assertTrue(
            Notification.objects.filter(user=self.admin, url=reverse("panel:report", args=[report.pk])).exists()
        )
        self.assertFalse(Notification.objects.filter(user=self.employer).exists())

    def test_form_needs_a_reason_and_a_description(self):
        self.client.force_login(self.stranger)
        url = reverse("reports:user", args=[self.sara.pk])
        for data in ({"reason": "spam"}, {"description": "x"}, {"reason": "bad", "description": "x"}):
            self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertFalse(Report.objects.exists())

    def test_impossible_targets(self):
        draft = self.make_project(self.employer, status=Project.Status.DRAFT)
        for reporter, target in (
            (self.sara, {"target_user": self.sara}), (self.sara, {"target_user": self.admin}),
            (self.employer, {"project": self.project}), (self.sara, {"project": draft}),
            (self.admin, {"target_user": self.sara}),
        ):
            with self.subTest(target=target):
                with self.assertRaises(ReportError):
                    file_report(reporter, reason="spam", description="x", **target)
                with self.assertRaises(DatabaseError), transaction.atomic():
                    Report.objects.create(reporter=reporter, reason="spam", description="x", **target)

    def test_hidden_project_cannot_be_reported(self):
        draft = self.make_project(self.employer, status=Project.Status.DRAFT)
        self.client.force_login(self.stranger)
        response = self.client.get(reverse("reports:project", args=[draft.pk]))
        self.assertEqual(response.status_code, 404)

    def test_one_open_report_per_target(self):
        first = self.report()
        with self.assertRaises(ReportError):
            self.report()
        close_report(first.pk, self.admin, "dismissed")
        self.report()

    def test_users_see_only_their_own_reports_without_the_admin_note(self):
        report = self.report()
        close_report(report.pk, self.admin, "resolved", "secret note")
        url = reverse("reports:mine")
        self.client.force_login(self.sara)
        response = self.client.get(url)
        self.assertContains(response, "Asks for money")
        self.assertNotContains(response, "secret note")
        self.client.force_login(self.reza)
        self.assertNotContains(self.client.get(url), "Asks for money")

    def test_closing_is_final_and_tells_the_reporter(self):
        report = self.report(target_user=self.reza)
        self.client.post(reverse("panel:report_close", args=[report.pk]), {"status": "resolved"})
        report.refresh_from_db()
        self.assertEqual((report.status, report.handled_by), ("resolved", self.admin))
        self.assertTrue(Notification.objects.filter(user=self.sara, kind="moderation").exists())
        with self.assertRaises(ReportError):
            close_report(report.pk, self.admin, "dismissed")
        with self.assertRaises(DatabaseError), transaction.atomic():
            Report.objects.update(admin_note="changed")

    def test_reported_project_can_be_taken_down(self):
        report = self.report()
        self.client.post(reverse("panel:report_cancel_project", args=[report.pk]))
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, Project.Status.CANCELLED)
        self.assertTrue(Notification.objects.filter(user=self.employer, kind="project").exists())

    def test_running_contract_is_not_cancelled_by_the_panel(self):
        self.sign_contract()
        report = self.report()
        self.client.post(reverse("panel:report_cancel_project", args=[report.pk]))
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, Project.Status.IN_PROGRESS)


class StatsTests(PanelTestCase):
    def test_totals_come_from_the_tables(self):
        self.sign_contract()
        totals = stats.totals()
        self.assertEqual(totals["users"], {"total": 4, "active": 4, "blocked": 0})
        self.assertEqual(totals["projects"]["total"], 1)
        self.assertEqual(totals["proposals"], {"total": 2, "pending": 0})
        self.assertEqual(totals["contracts"], {"total": 1, "running": 1})

    def test_weeks_start_on_saturday(self):
        def bars(today):
            return [b["value"] for b in stats.weekly(Project.objects.all(), "created_at", today)]

        created = timezone.localtime(self.project.created_at).date()
        saturday = created - timedelta(days=(created.weekday() + 2) % 7)
        self.assertEqual(bars(saturday + timedelta(days=6))[-1], 1)
        self.assertEqual(bars(saturday + timedelta(days=7))[-2:], [1, 0])
        self.assertEqual(sum(bars(saturday + timedelta(weeks=stats.WEEKS))), 0)

    def test_status_chart_lists_every_status(self):
        rows = {r["label"]: (r["value"], r["percent"]) for r in stats.by_status(Proposal)}
        self.assertEqual(rows["در انتظار"], (2, 100))
        self.assertEqual(len(rows), len(Proposal.Status.choices))

    def test_empty_tables_do_not_break_the_charts(self):
        rows = stats.weekly(Project.objects.none(), "created_at", date(2026, 12, 22))
        self.assertEqual({r["percent"] for r in rows}, {0})
