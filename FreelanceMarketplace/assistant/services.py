"""
One question to the assistant: collect the allowed data, ask the model, check the
answer, store both messages. Nothing is stored when the model fails, so the history
never contains a question without an answer.
"""
import json
import re
from decimal import Decimal

from django.db import transaction

from projects.models import Category, Project, Skill
from proposals.models import Proposal

from . import client, prompts
from .client import AIError
from .context import matching_projects, profile_facts, project_facts
from .models import AIConversation, AIMessage

T = AIMessage.Task
HISTORY = 10  # earlier messages that are sent along
CATALOG_LIMIT = 200

# used when the user picks a task without writing anything
DEFAULT_TEXT = {
    T.SUGGEST: "پروژه‌های مناسب من را پیشنهاد بده.",
    T.ANALYZE: "این پروژه را برای من تحلیل کن.",
    T.PROPOSAL: "برای این پروژه یک متن پیشنهاد بنویس.",
}
NEEDS_PROJECT = (T.ANALYZE, T.PROPOSAL)
NO_PROJECT = (T.DRAFT, T.SUGGEST)


def _history(conversation):
    if conversation is None:
        return []
    latest = list(conversation.messages.order_by("-id")[:HISTORY])[::-1]
    return [
        {
            "role": m.role,
            # the model must see the draft itself to be able to change it
            "content": json.dumps(m.data, ensure_ascii=False)
            if m.role == AIMessage.Role.ASSISTANT and m.task == T.DRAFT and m.data
            else m.content,
        }
        for m in latest
    ]


def _clean_draft(raw, categories, skills):
    """Keeps only valid values; names that are not in our catalogue are dropped."""
    def known(names, catalog):
        lookup = {name.lower(): name for name in catalog}
        names = names if isinstance(names, list) else []
        found = [lookup[str(n).strip().lower()] for n in names if str(n).strip().lower() in lookup]
        return list(dict.fromkeys(found))

    def text(key):
        return str(raw.get(key) or "").strip()

    if not isinstance(raw, dict) or not text("title") or not text("description"):
        raise AIError("پیش‌نویس کامل نبود. کمی بیشتر درباره‌ی پروژه بنویسید.")
    try:
        budget = int(Decimal(str(raw.get("budget") or 0)))
    except (ArithmeticError, ValueError):
        budget = 0
    questions = raw.get("questions") if isinstance(raw.get("questions"), list) else []
    return {
        "title": text("title")[:200],
        "description": text("description"),
        "categories": known(raw.get("categories"), categories),
        "skills": known(raw.get("skills"), skills),
        "pricing_type": "hourly" if raw.get("pricing_type") == "hourly" else "fixed",
        "budget": budget if 0 < budget < 10**10 else 0,
        "questions": [str(q).strip() for q in questions if str(q).strip()][:3],
    }


def _answer(user, task, project, messages):
    """Returns (text, data) for the task."""
    def ask(data, schema=None):
        return client.complete([prompts.system_message(task, data), *messages], schema)

    if task == T.DRAFT:
        categories = list(Category.objects.values_list("title", flat=True)[:CATALOG_LIMIT])
        skills = list(Skill.objects.values_list("name", flat=True)[:CATALOG_LIMIT])
        raw = client.parse_json(
            ask({"categories": categories, "skills": skills},
                prompts.draft_schema(categories, skills))
        )
        return "پیش‌نویس پروژه آماده است. آن را بررسی کنید و در فرم پروژه کامل کنید.", _clean_draft(
            raw, categories, skills
        )

    if task == T.SUGGEST:
        matches = matching_projects(user)
        if not matches:  # nothing to explain, so the model is not needed
            return (
                "الان پروژه‌ی بازی که با مهارت‌های شما جور باشد پیدا نشد. "
                "مهارت‌های پروفایل خود را کامل کنید تا پیشنهادها دقیق‌تر شوند.", None
            )
        facts = [{**project_facts(p, 400), "matched_skills": p.matched_skills} for p in matches]
        return ask({"user_profile": profile_facts(user), "projects": facts}), {
            "projects": [p.pk for p in matches]
        }

    data = {"user_profile": profile_facts(user)}
    if project is not None:
        data["selected_project"] = project_facts(project)
    elif task == T.CHAT:
        data["matching_projects"] = [project_facts(p, 200) for p in matching_projects(user, 3)]
    return ask(data), None


def ask(user, *, task, text="", project=None, conversation=None):
    """
    Returns the two new messages. The caller has checked that `project` is visible to
    the user and that `conversation` belongs to the user.
    """
    text = text.strip() or DEFAULT_TEXT.get(task, "")
    if not text:
        raise AIError("پیام خود را بنویسید.")
    if task in NEEDS_PROJECT and project is None:
        raise AIError("اول پروژه را انتخاب کنید.")
    if task in NO_PROJECT:
        project = None

    # no transaction is open while we wait for the model
    content, data = _answer(
        user, task, project, [*_history(conversation), {"role": "user", "content": text}]
    )
    with transaction.atomic():
        if conversation is None:
            conversation = AIConversation.objects.create(
                user=user, title=" ".join(text.split())[:80]
            )
        else:
            conversation.save(update_fields=["updated_at"])
        common = {"conversation": conversation, "task": task, "project": project}
        question = AIMessage.objects.create(role=AIMessage.Role.USER, content=text, **common)
        answer = AIMessage.objects.create(
            role=AIMessage.Role.ASSISTANT, content=content, data=data, **common
        )
    return question, answer


# ------------------------------------------------ using an answer in a form
def _own_answer(user, pk, task):
    if not str(pk or "").isdecimal():
        return None
    return AIMessage.objects.filter(
        pk=pk, conversation__user=user, role=AIMessage.Role.ASSISTANT, task=task
    ).first()


def _plain(text):
    """Form fields show plain text, so the Markdown signs of the model are removed."""
    return re.sub(r"\*\*|^[ \t]*#{1,6}[ \t]*", "", text, flags=re.MULTILINE)


def project_initial(user, message_id):
    """Initial values of the project form from a draft; {} if it is not the user's own."""
    answer = _own_answer(user, message_id, T.DRAFT)
    if answer is None or not answer.data:
        return {}
    d = answer.data
    return {
        "title": d["title"],
        "description": _plain(d["description"]),
        "pricing_type": d["pricing_type"],
        "budget": d["budget"] or None,
        "categories": Category.objects.filter(title__in=d["categories"]),
        "skills": Skill.objects.filter(name__in=d["skills"]),
    }


def proposal_initial(user, message_id, project):
    answer = _own_answer(user, message_id, T.PROPOSAL)
    if answer is None or answer.project_id != project.pk:
        return {}
    return {"cover_letter": _plain(answer.content)}


def prepare(user, messages):
    """Adds what the page shows next to an answer: project cards and form buttons."""
    messages = list(messages)
    ids = {pk for m in messages for pk in ((m.data or {}).get("projects") or [])}
    # looked up again: a project may have been closed since the suggestion
    projects = {p.pk: p for p in Project.objects.public().filter(pk__in=ids)}
    applied = set(
        Proposal.objects.filter(freelancer=user).values_list("project_id", flat=True)
    )
    for m in messages:
        m.cards = [projects[pk] for pk in (m.data or {}).get("projects") or [] if pk in projects]
        m.can_apply = bool(
            m.role == AIMessage.Role.ASSISTANT and m.task == T.PROPOSAL and m.project
            and m.project.is_public and m.project_id not in applied
            and m.project.employer_id != user.pk
        )
    return messages
