"""Small factories shared by the test modules (not used by the application)."""
from itertools import count

from django.test import TestCase
from django.utils import timezone

from accounts.models import Admin, User
from projects.models import Project
from proposals import services
from proposals.models import Proposal
from wallet import services as wallet

_seq = count(1)


class MarketplaceTestCase(TestCase):
    """One open project with an employer and two freelancers who sent proposals."""

    @classmethod
    def setUpTestData(cls):
        cls.employer = cls.make_user("Employer")
        cls.sara = cls.make_user("Sara")
        cls.reza = cls.make_user("Reza")
        cls.stranger = cls.make_user("Stranger")
        cls.admin = cls.make_user("Admin")
        Admin.objects.create(user=cls.admin, granted_at=timezone.now())
        wallet.deposit(cls.employer, 100_000)  # contracts need money for the escrow
        cls.project = cls.make_project(cls.employer)
        cls.sara_proposal = cls.make_proposal(cls.project, cls.sara)
        cls.reza_proposal = cls.make_proposal(cls.project, cls.reza)

    @staticmethod
    def make_user(name):
        # tests use force_login, so no real (slow) password hash is needed
        return User.objects.create(
            first_name=name, last_name="Test",
            email=f"{name.lower()}{next(_seq)}@example.com", password="!" * 40,
        )

    @staticmethod
    def make_project(employer, **extra):
        data = {
            "title": "Test project", "description": "Description",
            "pricing_type": "fixed", "budget": 1000, "status": Project.Status.OPEN,
        }
        return Project.objects.create(employer=employer, **{**data, **extra})

    @staticmethod
    def make_proposal(project, freelancer, **extra):
        data = {"amount": 900, "cover_letter": "Hello", "estimated_days": 10}
        return Proposal.objects.create(
            project=project, freelancer=freelancer, **{**data, **extra}
        )

    @staticmethod
    def make_offer(proposal, **extra):
        data = {"amount": 950, "duration_days": 7, "terms": "Agreed terms"}
        return services.send_offer(proposal.pk, **{**data, **extra})

    def sign_contract(self):
        """Sara gets an offer and accepts it."""
        return services.accept_offer(self.make_offer(self.sara_proposal).pk)
