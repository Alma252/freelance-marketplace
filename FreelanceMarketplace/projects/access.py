"""Who may open the page of a project."""
from django.http import Http404
from django.shortcuts import get_object_or_404

from accounts.models import is_admin

from .models import Project


def get_visible_project(user, pk):
    """
    The project, or Http404. Public projects are visible to everyone who is signed in;
    the others only to the owner, the freelancers who sent a proposal, and admins.
    """
    project = get_object_or_404(
        Project.objects.select_related("employer").prefetch_related("categories", "skills"),
        pk=pk,
    )
    if (
        project.is_public
        or project.employer_id == user.pk
        or project.proposals.filter(freelancer=user).exists()
        or is_admin(user)
    ):
        return project
    raise Http404
