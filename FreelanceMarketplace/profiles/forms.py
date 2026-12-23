from datetime import date
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from projects.models import Skill

from .images import clean_uploaded_image
from .models import MONTHS, Certificate, Education, PortfolioItem, Profile, WorkExperience
from .search import SORTS

MONTH_CHOICES = [(i + 1, name) for i, name in enumerate(MONTHS)]
MIN_YEAR, MAX_YEAR = 1950, 2100
AVATAR_MAX_BYTES = 3 * 1024 * 1024
PORTFOLIO_IMAGE_MAX_BYTES = 5 * 1024 * 1024


def _year_field(label, required=True):
    return forms.IntegerField(label=label, required=required, min_value=MIN_YEAR, max_value=MAX_YEAR)


def _clean_url(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        URLValidator(schemes=["http", "https"])(value)
    except ValidationError:
        raise ValidationError("لینک معتبر نیست؛ آدرس باید با http:// یا https:// شروع شود.")
    return value


class ProfileForm(forms.Form):
    first_name = forms.CharField(label="نام", max_length=100)
    last_name = forms.CharField(label="نام خانوادگی", max_length=100)
    professional_title = forms.CharField(
        label="عنوان حرفه‌ای", max_length=150, required=False
    )
    bio = forms.CharField(
        label="معرفی کوتاه (Bio)",
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 6}),
    )
    location = forms.CharField(label="شهر / مکان", max_length=150, required=False)
    hourly_rate = forms.DecimalField(
        label="نرخ ساعتی (تومان)",
        required=False,
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        error_messages={"min_value": "مقدار باید بزرگ‌تر از صفر باشد."},
    )
    availability = forms.ChoiceField(
        label="وضعیت همکاری",
        choices=Profile.Availability.choices,
        widget=forms.RadioSelect,
        initial=Profile.Availability.AVAILABLE,
    )
    skills = forms.ModelMultipleChoiceField(
        label="مهارت‌ها",
        queryset=Skill.objects.all(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    avatar = forms.ImageField(label="عکس پروفایل", required=False)

    def clean_first_name(self):
        v = self.cleaned_data["first_name"].strip()
        if not v:
            raise forms.ValidationError("نام نمی‌تواند خالی باشد.")
        return v

    def clean_last_name(self):
        v = self.cleaned_data["last_name"].strip()
        if not v:
            raise forms.ValidationError("نام خانوادگی نمی‌تواند خالی باشد.")
        return v

    def clean_avatar(self):
        return clean_uploaded_image(
            self.cleaned_data.get("avatar"), max_bytes=AVATAR_MAX_BYTES, square=400
        )



class WorkExperienceForm(forms.ModelForm):
    start_month = forms.TypedChoiceField(label="ماه شروع", choices=MONTH_CHOICES, coerce=int)
    start_year = _year_field("سال شروع")
    is_current = forms.BooleanField(label="هنوز در این شغل مشغول هستم", required=False)
    end_month = forms.TypedChoiceField(
        label="ماه پایان",
        choices=[("", "—")] + MONTH_CHOICES,
        coerce=int,
        empty_value=None,
        required=False,
    )
    end_year = _year_field("سال پایان", required=False)

    class Meta:
        model = WorkExperience
        fields = ["position", "company", "start_month", "start_year", "end_month", "end_year", "description"]
        labels = {
            "position": "عنوان شغلی",
            "company": "شرکت / کارفرما",
            "description": "توضیحات (اختیاری)",
        }
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    field_order = [
        "position", "company", "start_month", "start_year",
        "is_current", "end_month", "end_year", "description",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.end_year is None:
            self.initial["is_current"] = True

    def clean(self):
        data = super().clean()
        today = date.today()
        now = (today.year, today.month)
        start = (data.get("start_year"), data.get("start_month"))
        has_start = all(start)
        if has_start and start > now:
            self.add_error("start_year", "تاریخ شروع نمی‌تواند در آینده باشد.")
        if data.get("is_current"):
            data["end_year"] = None
            data["end_month"] = None
        else:
            end = (data.get("end_year"), data.get("end_month"))
            if not all(end):
                if "end_year" not in self.errors:
                    self.add_error(
                        "end_year",
                        "تاریخ پایان را وارد کنید یا «هنوز مشغول هستم» را انتخاب کنید.",
                    )
            elif has_start and end < start:
                self.add_error("end_year", "تاریخ پایان نمی‌تواند قبل از تاریخ شروع باشد.")
            elif end > now:
                self.add_error("end_year", "تاریخ پایان نمی‌تواند در آینده باشد.")
        return data


class EducationForm(forms.ModelForm):
    start_year = _year_field("سال شروع")
    in_progress = forms.BooleanField(label="هنوز در حال تحصیل هستم", required=False)
    end_year = _year_field("سال پایان", required=False)

    class Meta:
        model = Education
        fields = ["school", "degree", "field_of_study", "start_year", "end_year"]
        labels = {
            "school": "دانشگاه / مؤسسه",
            "degree": "مقطع یا مدرک",
            "field_of_study": "رشته‌ی تحصیلی (اختیاری)",
        }

    field_order = ["school", "degree", "field_of_study", "start_year", "in_progress", "end_year"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.end_year is None:
            self.initial["in_progress"] = True

    def clean(self):
        data = super().clean()
        start = data.get("start_year")
        if start and start > date.today().year:
            self.add_error("start_year", "سال شروع نمی‌تواند در آینده باشد.")
        if data.get("in_progress"):
            data["end_year"] = None
        else:
            end = data.get("end_year")
            if not end:
                if "end_year" not in self.errors:
                    self.add_error(
                        "end_year",
                        "سال پایان را وارد کنید یا «هنوز در حال تحصیل هستم» را انتخاب کنید.",
                    )
            elif start and end < start:
                self.add_error("end_year", "سال پایان نمی‌تواند قبل از سال شروع باشد.")
            elif end > date.today().year:
                self.add_error("end_year", "سال پایان نمی‌تواند در آینده باشد.")
        return data

class PortfolioForm(forms.ModelForm):
    description = forms.CharField(
        label="توضیحات (اختیاری)",
        required=False,
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 5}),
    )
    image = forms.ImageField(label="تصویر شاخص (اختیاری)", required=False)
    remove_image = forms.BooleanField(label="حذف تصویر فعلی", required=False)

    class Meta:
        model = PortfolioItem
        fields = ["title", "description", "project_url"]
        labels = {
            "title": "عنوان نمونه‌کار",
            "project_url": "لینک پروژه (اختیاری)",
        }

    def clean_title(self):
        v = self.cleaned_data["title"].strip()
        if not v:
            raise ValidationError("عنوان نمی‌تواند خالی باشد.")
        return v

    def clean_description(self):
        return (self.cleaned_data.get("description") or "").strip() or None

    def clean_project_url(self):
        return _clean_url(self.cleaned_data.get("project_url"))

    def clean_image(self):
        return clean_uploaded_image(
            self.cleaned_data.get("image"),
            max_bytes=PORTFOLIO_IMAGE_MAX_BYTES,
            max_side=1600,
        )


class CertificateForm(forms.ModelForm):
    issuer = forms.CharField(label="صادرکننده", max_length=200)
    issued_date = forms.DateField(
        label="تاریخ صدور",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    expires_date = forms.DateField(
        label="تاریخ انقضا (اختیاری)",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    class Meta:
        model = Certificate
        fields = ["title", "issuer", "issued_date", "expires_date", "credential_url"]
        labels = {
            "title": "عنوان گواهی‌نامه",
            "credential_url": "لینک اعتبارسنجی (اختیاری)",
        }

    def clean_title(self):
        v = self.cleaned_data["title"].strip()
        if not v:
            raise ValidationError("عنوان نمی‌تواند خالی باشد.")
        return v

    def clean_credential_url(self):
        return _clean_url(self.cleaned_data.get("credential_url"))

    def clean(self):
        data = super().clean()
        issued, expires = data.get("issued_date"), data.get("expires_date")
        if issued and issued > date.today():
            self.add_error("issued_date", "تاریخ صدور نمی‌تواند در آینده باشد.")
        if issued and expires and expires < issued:
            self.add_error("expires_date", "تاریخ انقضا نمی‌تواند قبل از تاریخ صدور باشد.")
        return data


class FreelancerSearchForm(forms.Form):
    """Every field is optional; an invalid value is ignored instead of failing the page."""

    q = forms.CharField(required=False)
    skills = forms.ModelMultipleChoiceField(Skill.objects.all(), required=False)
    category = forms.IntegerField(required=False, min_value=1)
    availability = forms.ChoiceField(choices=Profile.Availability.choices, required=False)
    max_rate = forms.DecimalField(required=False, min_value=0, max_digits=12)
    sort = forms.ChoiceField(choices=[(k, v[0]) for k, v in SORTS.items()], required=False)
