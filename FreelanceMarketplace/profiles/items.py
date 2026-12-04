from dataclasses import dataclass

from .forms import CertificateForm, EducationForm, PortfolioForm, WorkExperienceForm
from .models import Certificate, Education, PortfolioItem, WorkExperience


@dataclass(frozen=True)
class ItemKind:
    key: str  # used in URLs
    model: type
    form: type
    singular: str
    plural: str
    limit: int  # keep in sync with the trigger arguments in migration 007
    has_image: bool = False


KINDS = {
    k.key: k
    for k in (
        ItemKind("portfolio", PortfolioItem, PortfolioForm, "نمونه‌کار", "نمونه‌کارها", 20, True),
        ItemKind("work", WorkExperience, WorkExperienceForm, "سابقه‌ی کاری", "سوابق کاری", 15),
        ItemKind("education", Education, EducationForm, "سابقه‌ی تحصیلی", "سوابق تحصیلی", 10),
        ItemKind("certificate", Certificate, CertificateForm, "گواهی‌نامه", "گواهی‌نامه‌ها", 20),
    )
}