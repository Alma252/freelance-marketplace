from django import forms

MIN_AMOUNT = 10_000
MAX_AMOUNT = 1_000_000_000


class AmountForm(forms.Form):
    """Whole tomans only. The simulated gateway asks for no card or bank data."""

    amount = forms.IntegerField(
        label="مبلغ (تومان)",
        min_value=MIN_AMOUNT,
        max_value=MAX_AMOUNT,
        error_messages={
            "required": "مبلغ را وارد کنید.",
            "invalid": "مبلغ را به‌صورت عدد وارد کنید.",
            "min_value": "حداقل مبلغ ۱۰٬۰۰۰ تومان است.",
            "max_value": "حداکثر مبلغ در هر بار ۱٬۰۰۰٬۰۰۰٬۰۰۰ تومان است.",
        },
    )
