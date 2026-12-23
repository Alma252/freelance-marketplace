"""
Semantic search: find projects by meaning, not only by the same words.

An embedding model turns a text into a list of numbers (a vector); texts with a
similar meaning get vectors that point in a similar direction. We keep one vector
per project and compare the vector of the search query with them (cosine
similarity). At the size of this platform, Python can do that comparison itself.

Only public data is sent to the model: title, description, skills and categories
of open projects, and the search query.
"""
import hashlib
import math

from django.conf import settings
from django.core.cache import cache

from accounts.ratelimit import over_limit
from assistant import client
from assistant.client import AIError

from .models import ProjectEmbedding

# Measured with bge-m3: related Persian texts score 0.45-0.65, unrelated ones below 0.4.
MIN_SCORE = 0.43
MARGIN = 0.08  # results this much weaker than the best one are left out
BATCH = 20  # texts per request to the model
MAX_NEW_PER_SEARCH = 40  # the rest is indexed by run_automations
QUERY_LIMIT, QUERY_WINDOW = 30, 600  # new queries per user (the free quota is small)


def enabled():
    return bool(settings.AI_BASE_URL and settings.AI_EMBED_MODEL)


def _text(project):
    words = [c.title for c in project.categories.all()] + [s.name for s in project.skills.all()]
    return f"{project.title}\n{project.description}\n{'، '.join(words)}"[:4000]


def _hash(text):
    return hashlib.sha256(f"{settings.AI_EMBED_MODEL}\n{text}".encode()).hexdigest()


def index(projects, limit):
    """Make vectors for the new or changed projects of this queryset; returns how many."""
    known = dict(
        ProjectEmbedding.objects.filter(project__in=projects.values("pk"))
        .values_list("project_id", "content_hash")
    )
    stale = []
    for project in projects.prefetch_related(None).prefetch_related("categories", "skills"):
        text = _text(project)
        if known.get(project.pk) != _hash(text):
            stale.append((project, text))
    stale = stale[:limit]
    for start in range(0, len(stale), BATCH):
        batch = stale[start:start + BATCH]
        vectors = client.embed([text for _, text in batch])
        ProjectEmbedding.objects.bulk_create(
            [
                ProjectEmbedding(project=project, model=settings.AI_EMBED_MODEL,
                                 content_hash=_hash(text), vector=vector)
                for (project, text), vector in zip(batch, vectors)
            ],
            update_conflicts=True,
            unique_fields=["project"],
            update_fields=["model", "content_hash", "vector", "updated_at"],
        )
    return len(stale)


def _query_vector(query, user_id):
    """Cached: paging and changing filters does not ask the model again."""
    key = "semantic:" + _hash(query)
    vector = cache.get(key)
    if vector is None:
        if over_limit("semantic", user_id, QUERY_LIMIT, QUERY_WINDOW):
            raise AIError("تعداد جست‌وجوهای معنایی زیاد شده است. چند دقیقه بعد دوباره تلاش کنید.")
        vector = client.embed([query])[0]
        cache.set(key, vector, 3600)
    return vector


def _cosine(a, b):
    length = math.hypot(*a) * math.hypot(*b)
    return sum(x * y for x, y in zip(a, b)) / length if length else 0.0


def search(query, projects, user_id):
    """Ids of the projects in this queryset that match the query, best first."""
    wanted = _query_vector(query, user_id)
    index(projects, MAX_NEW_PER_SEARCH)
    scored = sorted(
        (
            (_cosine(wanted, vector), pk)
            for pk, vector in ProjectEmbedding.objects.filter(
                project__in=projects.values("pk"), model=settings.AI_EMBED_MODEL
            ).values_list("project_id", "vector")
        ),
        reverse=True,
    )
    if not scored:
        return []
    threshold = max(MIN_SCORE, scored[0][0] - MARGIN)
    return [pk for score, pk in scored if score >= threshold]
