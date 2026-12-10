from django import forms

from .models import Trip


class TripForm(forms.ModelForm):
    class Meta:
        model = Trip
        fields = ["name", "resort", "start_date", "end_date"]
        labels = {
            "name": "Название",
            "resort": "Курорт",
            "start_date": "Начало",
            "end_date": "Окончание",
        }
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Например, февраль в Шерегеше"}),
            "resort": forms.TextInput(attrs={"placeholder": "Например, Шерегеш"}),
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def clean(self):
        cleaned_data = super().clean()
        start = cleaned_data.get("start_date")
        end = cleaned_data.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "Дата окончания должна быть не раньше даты начала.")
        return cleaned_data
