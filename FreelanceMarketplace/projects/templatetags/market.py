"""Small helpers of the project cards and the front page."""
from django import template
from django.utils import timezone
from django.utils.timesince import timesince

register = template.Library()

PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

# A project has no picture of its own: its category decides the cover and the icon.
# Checked in this order, because "طراحی و توسعه وب" also contains "طراحی".
TOPICS = (
    ("data", ("داده", "data")),
    ("web", ("وب", "برنامه", "نرم‌افزار", "web")),
    ("design", ("طراحی", "گرافیک", "رابط", "موبایل", "design")),
)

COVERS = {
    "data": ("data.webp",),
    "web": ("web.webp", "web2.webp"),
    "design": ("design.svg", "design2.webp"),
    "other": ("other.webp",),
}


@register.filter
def fa_digits(value):
    return str(value).translate(PERSIAN_DIGITS)


@register.filter
def ago(moment):
    """Only the biggest unit: "۳ روز پیش", not "۳ روز، ۴ ساعت پیش"."""
    if (timezone.now() - moment).total_seconds() < 60:
        return "همین حالا"
    return fa_digits(f"{timesince(moment, depth=1)} پیش")


@register.filter
def topic(category):
    """Name of the icon for a category: data, web, design or other."""
    title = str(category).lower()
    for name, words in TOPICS:
        if any(word in title for word in words):
            return name
    return "other"


def project_topic(project):
    return next((t for c in project.categories.all() if (t := topic(c)) != "other"), "other")


@register.filter
def cover(project):
    """Static path of the cover picture of a project."""
    pictures = COVERS[project_topic(project)]
    return "images/covers/" + pictures[project.pk % len(pictures)]  # always the same for a project


@register.filter
def art(project):
    """Static path of the illustration beside the description."""
    return f"images/art/{project_topic(project)}.webp"
