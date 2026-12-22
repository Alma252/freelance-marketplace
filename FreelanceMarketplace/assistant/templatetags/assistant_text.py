import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

BULLET = re.compile(r"^\s*[-*•]\s+")
HEADING = re.compile(r"^\s*#{1,6}\s*")


@register.filter
def ai_text(value):
    """
    The little Markdown that models use (bold, headings, bullets) as HTML.
    Everything is escaped first, so an answer can never add its own tags or links.
    """
    html, in_list = [], False
    for line in escape(value or "").splitlines():
        line = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", line)
        is_item = bool(BULLET.match(line))
        if is_item != in_list:
            html.append("<ul>" if is_item else "</ul>")
            in_list = is_item
        if is_item:
            html.append(f"<li>{BULLET.sub('', line)}</li>")
        elif HEADING.match(line):
            html.append(f"<p><strong>{HEADING.sub('', line)}</strong></p>")
        elif line.strip():
            html.append(f"<p>{line}</p>")
    if in_list:
        html.append("</ul>")
    return mark_safe("".join(html))
