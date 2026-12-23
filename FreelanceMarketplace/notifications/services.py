"""
What the platform tells its users, in one place.

Each `on_*` function describes one event. They are called by the services that make
the change, INSIDE their transaction: if the change is rolled back, its notification
disappears too. `email=True` also queues an e-mail (see automations.py).
"""
from django.urls import reverse
from django.utils import timezone

from accounts.models import Admin, User

from .models import Notification

K = Notification.Kind


def notify(user_id, kind, title, *, body="", url="", email=False):
    return Notification.objects.create(
        user_id=user_id,
        kind=kind,
        title=title[:200],
        body=body,
        url=url,
        email_status=(
            Notification.EmailStatus.PENDING if email else Notification.EmailStatus.NONE
        ),
    )


def unread_count(user):
    return Notification.objects.filter(user=user, read_at__isnull=True).count()


def mark_read(user, **filters):
    return Notification.objects.filter(
        user=user, read_at__isnull=True, **filters
    ).update(read_at=timezone.now())


# ---------------------------------------------------------- hiring (section 3)
def _review_url(project):
    return reverse("proposals:review", args=[project.pk])


def _offer_url(offer):
    return reverse("proposals:offer", args=[offer.pk])


def _workspace_url(project):
    return reverse("workspace:detail", args=[project.pk])


def on_proposal_sent(project, proposal):
    notify(
        project.employer_id, K.PROPOSAL, f"پیشنهاد جدید برای «{project.title}»",
        body=f"{proposal.freelancer.get_full_name()} برای پروژه‌ی شما پیشنهاد فرستاد.",
        url=_review_url(project), email=True,
    )


def on_proposal_rejected(project, freelancer_id):
    notify(
        freelancer_id, K.PROPOSAL, f"پیشنهاد شما برای «{project.title}» پذیرفته نشد",
        url=reverse("proposals:mine"),
    )


def on_proposal_withdrawn(project, proposal):
    notify(
        project.employer_id, K.PROPOSAL, f"یک پیشنهاد برای «{project.title}» پس گرفته شد",
        body=f"{proposal.freelancer.get_full_name()} از پیشنهاد خود انصراف داد.",
        url=_review_url(project),
    )


def on_offer_sent(project, offer):
    notify(
        offer.proposal.freelancer_id, K.OFFER, f"قرارداد جدید برای «{project.title}»",
        body="کارفرما برای شما قرارداد فرستاده است. شرایط را بررسی کنید و پاسخ بدهید.",
        url=_offer_url(offer), email=True,
    )


def on_offer_withdrawn(project, offer):
    notify(
        offer.proposal.freelancer_id, K.OFFER,
        f"کارفرما قرارداد «{project.title}» را پس گرفت", url=_offer_url(offer),
    )


def on_offer_declined(project, offer):
    notify(
        project.employer_id, K.OFFER, f"قرارداد «{project.title}» رد شد",
        body=f"{offer.proposal.freelancer.get_full_name()} شرایط قرارداد را نپذیرفت. "
             "می‌توانید قرارداد دیگری بفرستید.",
        url=_offer_url(offer), email=True,
    )


def on_offer_accepted(project, offer):
    notify(
        project.employer_id, K.OFFER, f"قرارداد «{project.title}» پذیرفته شد",
        body=f"همکاری با {offer.proposal.freelancer.get_full_name()} شروع شد.",
        url=_workspace_url(project), email=True,
    )


# ------------------------------------------------------------------- messages
def on_message(conversation, message, recipient_id):
    """One unread notification per conversation, however many messages arrive."""
    url = reverse("workspace:conversation", args=[conversation.pk])
    waiting = Notification.objects.filter(
        user_id=recipient_id, kind=K.MESSAGE, url=url, read_at__isnull=True
    )
    if not waiting.exists():
        notify(
            recipient_id, K.MESSAGE, f"پیام جدید از {message.sender.get_full_name()}",
            body=conversation.project.title, url=url,
        )


def on_conversation_opened(conversation, user):
    mark_read(
        user, kind=K.MESSAGE,
        url=reverse("workspace:conversation", args=[conversation.pk]),
    )


# ------------------------------------------------------- project and delivery
def on_project_cancelled(project, freelancer_ids):
    for freelancer_id in freelancer_ids:
        notify(
            freelancer_id, K.PROJECT, f"پروژه‌ی «{project.title}» لغو شد",
            url=reverse("proposals:mine"), email=True,
        )


def on_delivery(project, delivery):
    notify(
        project.employer_id, K.DELIVERY, f"کار پروژه‌ی «{project.title}» تحویل داده شد",
        body=f"نسخه‌ی {delivery.version_no}: {delivery.title}",
        url=_workspace_url(project) + "#deliveries", email=True,
    )


def on_revision_requested(project, delivery, description):
    notify(
        delivery.freelancer_id, K.DELIVERY, f"درخواست اصلاح برای «{project.title}»",
        body=description[:500], url=_workspace_url(project) + "#deliveries", email=True,
    )


def on_delivery_approved(project, delivery):
    notify(
        delivery.freelancer_id, K.DELIVERY, f"پروژه‌ی «{project.title}» تکمیل شد",
        body="کارفرما نتیجه‌ی کار را تأیید کرد. حالا می‌توانید نظر ثبت کنید.",
        url=_workspace_url(project) + "#reviews", email=True,
    )


def on_review(project, review):
    notify(
        review.reviewee_id, K.REVIEW, f"نظر جدید برای «{project.title}»",
        body=f"امتیاز {review.rating} از ۵", url=_workspace_url(project) + "#reviews",
    )


# ---------------------------------------------------- moderation (admin panel)
def on_project_removed_by_admin(project):
    notify(
        project.employer_id, K.PROJECT, f"مدیر پروژه‌ی «{project.title}» را لغو کرد",
        body="پروژه به دلیل نقض قوانین پلتفرم لغو شد.",
        url=reverse("projects:detail", args=[project.pk]), email=True,
    )


def on_report_filed(report):
    admins = Admin.objects.filter(user__status=User.STATUS_ACTIVE)
    for admin_id in admins.values_list("user_id", flat=True):
        notify(
            admin_id, K.MODERATION, f"گزارش تخلف: {report.target_label}",
            body=report.get_reason_display(),
            url=reverse("panel:report", args=[report.pk]),
        )


def on_report_closed(report):
    notify(
        report.reporter_id, K.MODERATION, f"گزارش شما بررسی شد: {report.target_label}",
        body=f"نتیجه: {report.get_status_display()}", url=reverse("reports:mine"),
    )


# ---------------------------------------------------------------- invitations
def on_invitation(project, invitation):
    notify(
        invitation.freelancer_id, K.PROJECT, f"دعوت به پروژه‌ی «{project.title}»",
        body="کارفرما از شما خواسته است برای این پروژه پیشنهاد بفرستید.",
        url=reverse("projects:detail", args=[project.pk]), email=True,
    )


def on_invitation_declined(project, invitation):
    notify(
        project.employer_id, K.PROJECT, f"دعوت شما برای «{project.title}» رد شد",
        body=f"{invitation.freelancer.get_full_name()} دعوت را نپذیرفت.",
        url=reverse("proposals:review", args=[project.pk]),
    )


# -------------------------------------------------------------------- escrow
def on_escrow_unfunded(project, offer):
    """The freelancer tried to accept, but the employer's wallet is too low."""
    notify(
        project.employer_id, K.PROJECT, f"موجودی کیف پول برای «{project.title}» کافی نیست",
        body="فریلنسر می‌خواهد قرارداد را بپذیرد. کیف پول خود را شارژ کنید.",
        url=reverse("wallet:detail"), email=True,
    )


def on_escrow_closed(project, escrow, freelancer_id):
    amount = f"{escrow.remaining:,.0f} تومان"
    if escrow.status == "released":
        notify(
            freelancer_id, K.PROJECT, f"دستمزد «{project.title}» واریز شد",
            body=f"{amount} به کیف پول شما اضافه شد.", url=reverse("wallet:detail"), email=True,
        )
    else:
        notify(
            project.employer_id, K.PROJECT, f"مبلغ امانت «{project.title}» برگشت",
            body=f"{amount} به کیف پول شما برگشت.", url=reverse("wallet:detail"), email=True,
        )


# ------------------------------------------------------------------ disputes
def on_dispute_opened(project, dispute, other_party_id):
    notify(
        other_party_id, K.MODERATION, f"اختلاف برای «{project.title}» ثبت شد",
        body="تا رأی مدیر، وضعیت پروژه تغییر نمی‌کند.",
        url=_workspace_url(project), email=True,
    )
    admins = Admin.objects.filter(user__status=User.STATUS_ACTIVE)
    for admin_id in admins.values_list("user_id", flat=True):
        notify(
            admin_id, K.MODERATION, f"اختلاف تازه: {project.title}",
            url=reverse("panel:dispute", args=[dispute.pk]), email=True,
        )


def on_dispute_closed(project, dispute, party_ids):
    title = (
        f"رأی اختلاف «{project.title}» صادر شد" if dispute.status == "resolved"
        else f"اختلاف «{project.title}» پس گرفته شد"
    )
    for user_id in party_ids:
        notify(
            user_id, K.MODERATION, title, body=dispute.admin_note,
            url=_workspace_url(project), email=True,
        )


# ---------------------------------------------------------------- milestones
def on_milestone_approved(project, milestone, freelancer_id):
    notify(
        freelancer_id, K.DELIVERY, f"مرحله‌ی «{milestone.title}» تأیید شد",
        body=f"پروژه‌ی «{project.title}»، مبلغ مرحله: {milestone.amount:,.0f} تومان",
        url=_workspace_url(project), email=True,
    )


# ---------------------------------------------------------------- interviews
def _interviews_url():
    return reverse("interviews:list")


def on_interview_proposed(project, proposal):
    notify(
        proposal.freelancer_id, K.INTERVIEW, f"درخواست مصاحبه برای «{project.title}»",
        body="کارفرما چند زمان پیشنهاد داده است. یکی را انتخاب کنید.",
        url=_interviews_url(), email=True,
    )


def on_interview_scheduled(project, proposal, interview):
    when = timezone.localtime(interview.starts_at)
    notify(
        project.employer_id, K.INTERVIEW, f"زمان مصاحبه‌ی «{project.title}» تعیین شد",
        body=f"{proposal.freelancer.get_full_name()}، {when:%Y/%m/%d} ساعت {when:%H:%M}",
        url=_interviews_url(), email=True,
    )


def on_interview_declined(project, proposal):
    notify(
        project.employer_id, K.INTERVIEW, f"درخواست مصاحبه‌ی «{project.title}» رد شد",
        body=f"{proposal.freelancer.get_full_name()} هیچ‌کدام از زمان‌ها را نپذیرفت.",
        url=_interviews_url(), email=True,
    )


def on_interview_cancelled(project, user_id):
    notify(
        user_id, K.INTERVIEW, f"مصاحبه‌ی «{project.title}» لغو شد",
        url=_interviews_url(), email=True,
    )
