import os

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

ALLOWED_DELIVERY_EXTENSIONS = (
    ".pdf", ".zip", ".7z", ".png", ".jpg", ".jpeg", ".gif", ".webp",
    ".txt", ".md", ".csv", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
)


def max_delivery_file_size():
    return getattr(settings, "MAX_DELIVERY_FILE_SIZE", 10 * 1024 * 1024)


class MessageForm(forms.Form):
    body = forms.CharField(
        label="پیام",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={
            "required": "متن پیام نمی‌تواند خالی باشد.",
            "max_length": "پیام نباید بیشتر از ۲۰۰۰ کاراکتر باشد.",
        },
    )


class DeliveryForm(forms.Form):
    title = forms.CharField(
        label="عنوان تحویل",
        max_length=200,
        error_messages={"required": "عنوان را وارد کنید."},
    )
    description = forms.CharField(
        label="توضیحات کار انجام‌شده",
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 6}),
        error_messages={"required": "توضیحات را وارد کنید."},
    )
    result_url = forms.CharField(
        label="لینک دسترسی به نتیجه (اختیاری)", max_length=500, required=False
    )
    file = forms.FileField(label="فایل خروجی (اختیاری)", required=False, max_length=255)

    def clean_title(self):
        v = self.cleaned_data["title"].strip()
        if not v:
            raise ValidationError("عنوان را وارد کنید.")
        return v

    def clean_description(self):
        v = self.cleaned_data["description"].strip()
        if not v:
            raise ValidationError("توضیحات را وارد کنید.")
        return v

    def clean_result_url(self):
        url = (self.cleaned_data.get("result_url") or "").strip()
        if not url:
            return None
        try:
            URLValidator(schemes=["http", "https"])(url)
        except ValidationError:
            raise ValidationError("لینک معتبر نیست؛ آدرس باید با http:// یا https:// شروع شود.")
        return url

    def clean_file(self):
        f = self.cleaned_data.get("file")
        if not f:
            return None
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in ALLOWED_DELIVERY_EXTENSIONS:
            raise ValidationError(
                "نوع فایل مجاز نیست. پسوندهای مجاز: " + "، ".join(ALLOWED_DELIVERY_EXTENSIONS)
            )
        if f.size == 0:
            raise ValidationError("فایل خالی است.")
        if f.size > max_delivery_file_size():
            mb = max_delivery_file_size() // (1024 * 1024)
            raise ValidationError(f"حجم فایل نباید بیشتر از {mb} مگابایت باشد.")
        return f

    def clean(self):
        data = super().clean()
        if (
            "result_url" not in self.errors
            and "file" not in self.errors
            and not data.get("result_url")
            and not data.get("file")
        ):
            raise ValidationError("حداقل یکی از «فایل خروجی» یا «لینک نتیجه» را وارد کنید.")
        return data


class RevisionForm(forms.Form):
    description = forms.CharField(
        label="توضیحات اصلاح",
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "توضیحات درخواست اصلاح را وارد کنید."},
    )