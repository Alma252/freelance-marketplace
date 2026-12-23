from django import forms

from .services import DURATIONS, MAX_SLOTS


def _time_field(label, required=False):
    return forms.DateTimeField(
        label=label,
        required=required,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )


class InterviewForm(forms.Form):
    """Times are entered and shown in the site's time zone (Asia/Tehran)."""

    slot_1 = _time_field("زمان پیشنهادی اول", required=True)
    slot_2 = _time_field("زمان دوم (اختیاری)")
    slot_3 = _time_field("زمان سوم (اختیاری)")
    duration_minutes = forms.TypedChoiceField(
        label="مدت گفتگو", coerce=int, initial=30,
        choices=[(m, f"{m} دقیقه") for m in DURATIONS],
    )
    location = forms.CharField(
        label="روش گفتگو", max_length=300,
        widget=forms.TextInput(attrs={"placeholder": "مثلاً لینک جلسه یا شماره‌ی تماس"}),
    )
    note = forms.CharField(
        label="توضیح (اختیاری)", max_length=1000, required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def clean(self):
        data = super().clean()
        times = (data.pop(f"slot_{i}", None) for i in range(1, MAX_SLOTS + 1))
        data["slots"] = [t for t in times if t]
        return data
