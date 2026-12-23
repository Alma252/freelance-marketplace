from decimal import Decimal

from django import forms


class ProposalForm(forms.Form):
    amount = forms.DecimalField(
        label="مبلغ پیشنهادی (تومان)",
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        error_messages={"min_value": "مقدار باید بزرگ‌تر از صفر باشد."},
    )
    cover_letter = forms.CharField(
        label="توضیحات پیشنهاد",
        widget=forms.Textarea(attrs={"rows": 6}),
    )
    estimated_days = forms.IntegerField(
        label="زمان تخمینی انجام (روز)",
        min_value=1,
        error_messages={"min_value": "زمان باید حداقل یک روز باشد."},
    )
    estimated_hours = forms.DecimalField(
        label="تعداد ساعات تخمینی",
        required=False,
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        error_messages={"min_value": "تعداد ساعات باید بزرگ‌تر از صفر باشد."},
    )

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.project = project
        if project is not None and project.pricing_type == "fixed":
            # ساعت فقط برای پروژه‌ی ساعتی معنی دارد
            del self.fields["estimated_hours"]
        elif project is not None:
            self.fields["amount"].label = "نرخ ساعتی پیشنهادی (تومان)"

    def clean_cover_letter(self):
        text = self.cleaned_data["cover_letter"].strip()
        if not text:
            raise forms.ValidationError("توضیحات نمی‌تواند خالی باشد.")
        return text


class OfferForm(forms.Form):
    """The final terms of a contract (CharField strips, so blank terms are refused)."""

    amount = forms.DecimalField(
        label="مبلغ توافق‌شده (تومان)",
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        error_messages={
            "required": "مبلغ را وارد کنید.",
            "min_value": "مبلغ باید بزرگ‌تر از صفر باشد.",
        },
    )
    duration_days = forms.IntegerField(
        label="زمان انجام پروژه (روز)",
        min_value=1,
        max_value=3650,
        error_messages={
            "required": "زمان انجام پروژه را وارد کنید.",
            "min_value": "زمان باید حداقل یک روز باشد.",
            "max_value": "زمان نباید بیشتر از ۳۶۵۰ روز باشد.",
        },
    )
    terms = forms.CharField(
        label="شرایط و توضیحات قرارداد",
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 8}),
        error_messages={
            "required": "شرایط قرارداد را بنویسید.",
            "max_length": "شرایط قرارداد نباید بیشتر از ۵۰۰۰ کاراکتر باشد.",
        },
    )

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        if project.pricing_type == "hourly":
            self.fields["amount"].label = "نرخ ساعتی توافق‌شده (تومان)"