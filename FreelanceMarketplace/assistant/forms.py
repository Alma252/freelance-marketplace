from django import forms

from .models import AIMessage


class AskForm(forms.Form):
    text = forms.CharField(
        required=False, max_length=4000,
        error_messages={"max_length": "پیام حداکثر ۴۰۰۰ نویسه است."},
    )
    task = forms.ChoiceField(choices=AIMessage.Task.choices)
    project = forms.IntegerField(required=False)
    conversation = forms.IntegerField(required=False)
