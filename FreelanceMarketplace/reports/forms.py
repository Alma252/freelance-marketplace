from django import forms

from .models import Report


class ReportForm(forms.ModelForm):
    class Meta:
        model = Report
        fields = ("reason", "description")
        labels = {"reason": "دلیل گزارش", "description": "توضیحات"}
        widgets = {
            "description": forms.Textarea(
                attrs={"rows": 5, "placeholder": "چه اتفاقی افتاده است؟ جزئیات به بررسی سریع‌تر کمک می‌کند."}
            )
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reason"].choices = [("", "انتخاب کنید"), *Report.Reason.choices]
