from django import forms

from projects.models import Skill


class ProfileForm(forms.Form):
    first_name = forms.CharField(label="نام", max_length=100)
    last_name = forms.CharField(label="نام خانوادگی", max_length=100)
    professional_title = forms.CharField(
        label="عنوان حرفه‌ای", max_length=150, required=False
    )
    bio = forms.CharField(
        label="معرفی کوتاه (Bio)",
        required=False,
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 5}),
    )
    location = forms.CharField(label="شهر / مکان", max_length=150, required=False)
    skills = forms.ModelMultipleChoiceField(
        label="مهارت‌ها",
        queryset=Skill.objects.all(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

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