from decimal import Decimal

from django import forms

from .models import Category, Project, Skill


class ProjectForm(forms.Form):
    title = forms.CharField(label="عنوان پروژه", max_length=200)
    description = forms.CharField(label="توضیحات کامل", widget=forms.Textarea(attrs={"rows": 7}))
    pricing_type = forms.ChoiceField(
        label="نوع قیمت‌گذاری",
        choices=Project.PricingType.choices,
        widget=forms.RadioSelect,
        initial=Project.PricingType.FIXED,
    )
    budget = forms.DecimalField(
        label="بودجه / نرخ ساعتی (تومان)",
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        error_messages={"min_value": "مقدار باید بزرگ‌تر از صفر باشد."},
    )
    deadline = forms.DateField(
        label="مهلت تحویل (اختیاری)",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    categories = forms.ModelMultipleChoiceField(
        label="دسته‌بندی‌ها",
        queryset=Category.objects.all(),
        widget=forms.CheckboxSelectMultiple,
        error_messages={"required": "حداقل یک دسته‌بندی انتخاب کنید."},
    )
    skills = forms.ModelMultipleChoiceField(
        label="مهارت‌های موردنیاز",
        queryset=Skill.objects.all(),
        widget=forms.CheckboxSelectMultiple,
        error_messages={"required": "حداقل یک مهارت انتخاب کنید."},
    )

    def clean_title(self):
        title = self.cleaned_data["title"].strip()
        if not title:
            raise forms.ValidationError("عنوان نمی‌تواند خالی باشد.")
        return title

    def clean_description(self):
        desc = self.cleaned_data["description"].strip()
        if not desc:
            raise forms.ValidationError("توضیحات نمی‌تواند خالی باشد.")
        return desc