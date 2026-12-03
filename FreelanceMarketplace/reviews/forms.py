from django import forms

RATING_CHOICES = [
    (5, "۵ - عالی"),
    (4, "۴ - خوب"),
    (3, "۳ - متوسط"),
    (2, "۲ - ضعیف"),
    (1, "۱ - بسیار ضعیف"),
]


class ReviewForm(forms.Form):
    rating = forms.TypedChoiceField(
        label="امتیاز",
        choices=RATING_CHOICES,
        coerce=int,
        widget=forms.RadioSelect,
        error_messages={
            "required": "یک امتیاز از ۱ تا ۵ انتخاب کنید.",
            "invalid_choice": "امتیاز باید بین ۱ تا ۵ باشد.",
        },
    )
    comment = forms.CharField(
        label="نظر شما",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 4}),
        error_messages={
            "required": "متن نظر نمی‌تواند خالی باشد.",
            "max_length": "نظر نباید بیشتر از ۲۰۰۰ کاراکتر باشد.",
        },
    )