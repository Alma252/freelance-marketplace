"""Categories and skills are managed in the same way; this module holds the differences."""
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Value

from projects.models import Category, Skill


class CatalogError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


@dataclass(frozen=True)
class Kind:
    key: str
    model: type
    field: str  # the column with the name
    singular: str
    plural: str
    used_in: tuple  # relations that prevent deletion

    def with_usage(self):
        """Items with `label` and `uses` (number of projects and profiles)."""
        uses = sum((Count(name, distinct=True) for name in self.used_in), Value(0))
        return self.model.objects.annotate(label=F(self.field), uses=uses).order_by(self.field)

    @property
    def max_length(self):
        return self.model._meta.get_field(self.field).max_length


KINDS = {
    "categories": Kind("categories", Category, "title", "دسته‌بندی", "دسته‌بندی‌ها", ("projects",)),
    "skills": Kind("skills", Skill, "name", "مهارت", "مهارت‌ها", ("projects", "profiles")),
}


def save_item(kind, name, item=None):
    """Create an item, or rename `item`. Names are unique regardless of letter case."""
    name = " ".join((name or "").split())
    if not name:
        raise CatalogError("نام نمی‌تواند خالی باشد.")
    if len(name) > kind.max_length:
        raise CatalogError(f"نام حداکثر {kind.max_length} نویسه است.")
    item = item or kind.model()
    setattr(item, kind.field, name)
    try:
        with transaction.atomic():
            item.save()
    except IntegrityError as e:  # unique index on lower(name)
        raise CatalogError(f"{kind.singular} «{name}» از قبل وجود دارد.") from e
    return item


@transaction.atomic
def delete_item(kind, pk):
    """
    Deletes an item that nothing uses.

    `Model.delete()` would silently remove the item from every project and profile
    first (Django cascades many-to-many rows), so the usage is checked here. The row
    lock makes a project that is being saved with this item wait until we are done.
    """
    item = kind.model.objects.select_for_update().get(pk=pk)
    if any(getattr(item, relation).exists() for relation in kind.used_in):
        raise CatalogError("این مورد در پروژه‌ها یا پروفایل‌ها استفاده شده و قابل حذف نیست.")
    item.delete()
