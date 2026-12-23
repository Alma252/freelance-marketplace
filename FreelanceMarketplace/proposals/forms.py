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

    MAX_MILESTONES = 5

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        self.allows_milestones = project.pricing_type == "fixed"
        if self.allows_milestones:
            for i in range(1, self.MAX_MILESTONES + 1):
                self.fields[f"milestone_title_{i}"] = forms.CharField(
                    label=f"عنوان مرحله {i}", max_length=150, required=False
                )
                self.fields[f"milestone_amount_{i}"] = forms.DecimalField(
                    label=f"مبلغ مرحله {i}", max_digits=12, decimal_places=2,
                    min_value=Decimal("0.01"), required=False,
                )
        if project.pricing_type == "hourly":
            self.fields["amount"].label = "نرخ ساعتی توافق‌شده (تومان)"

    def main_fields(self):
        return [self[name] for name in ("amount", "duration_days", "terms")]

    def milestone_rows(self):
        if not self.allows_milestones:
            return []
        return [
            (self[f"milestone_title_{i}"], self[f"milestone_amount_{i}"])
            for i in range(1, self.MAX_MILESTONES + 1)
        ]

    def clean(self):
        """Turns the rows into cleaned_data["milestones"] = [(title, amount), ...]."""
        data = super().clean()
        rows = []
        if self.allows_milestones:
            for i in range(1, self.MAX_MILESTONES + 1):
                title = data.pop(f"milestone_title_{i}", "")
                amount = data.pop(f"milestone_amount_{i}", None)
                if title and amount:
                    rows.append((title, amount))
                elif title or amount:
                    raise forms.ValidationError(f"مرحله {i}: هم عنوان و هم مبلغ را وارد کنید.")
        if rows and len(rows) < 2:
            raise forms.ValidationError("برای پرداخت مرحله‌ای حداقل دو مرحله لازم است.")
        total = data.get("amount")
        if rows and total and sum(amount for _, amount in rows) != total:
            raise forms.ValidationError("جمع مبلغ مرحله‌ها باید برابر مبلغ قرارداد باشد.")
        data["milestones"] = rows
        return data
