"""
Access control of the project workspace.

Only two people may enter a project's workspace: the employer who owns the project
and the freelancer whose proposal was accepted. Everyone else (other freelancers,
admins, anonymous users) is refused. Every view of this app gets its access from
`get_workspace_access` / `workspace_access_required`, so the rule exists in ONE place.
"""
from dataclasses import dataclass
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404

from accounts.models import is_admin
from projects.lifecycle import EMPLOYER, FREELANCER
from projects.models import Project
from proposals.models import Proposal


@dataclass(frozen=True)
class WorkspaceAccess:
    project: Project
    proposal: Proposal  # the accepted proposal
    role: str  # EMPLOYER or FREELANCER

    @property
    def employer(self):
        return self.project.employer

    @property
    def freelancer(self):
        return self.proposal.freelancer

    @property
    def other_party(self):
        return self.freelancer if self.role == EMPLOYER else self.employer


def get_workspace_access(user, project_id, roles=None):
    """
    Return a WorkspaceAccess for `user`, or raise:
      PermissionDenied (403) - not a participant, an admin, or the role is not allowed
      Http404                - the project does not exist, or it has no accepted
                               proposal yet (so there is no workspace)
    """
    if is_admin(user):
        raise PermissionDenied("مدیر به فضای کاری پروژه‌ها دسترسی ندارد.")

    project = get_object_or_404(Project.objects.select_related("employer"), pk=project_id)
    proposal = (
        Proposal.objects.select_related("freelancer")
        .filter(project=project, status=Proposal.Status.ACCEPTED)
        .first()
    )

    if user.pk == project.employer_id:
        role = EMPLOYER
    elif proposal is not None and user.pk == proposal.freelancer_id:
        role = FREELANCER
    else:
        raise PermissionDenied("شما به فضای کاری این پروژه دسترسی ندارید.")

    if proposal is None:
        raise Http404  # employer of a project that has no chosen freelancer yet

    if roles is not None and role not in roles:
        raise PermissionDenied("شما مجاز به انجام این عملیات نیستید.")

    return WorkspaceAccess(project=project, proposal=proposal, role=role)


def workspace_access_required(roles=None):
    """
    View decorator (use with parentheses). The view must take `project_id`.
    Requires login, checks workspace access and puts the result on `request.workspace`.
    """

    def decorator(view):
        @wraps(view)
        def wrapper(request, project_id, *args, **kwargs):
            request.workspace = get_workspace_access(request.user, project_id, roles)
            return view(request, project_id, *args, **kwargs)

        return login_required(wrapper)

    return decorator
