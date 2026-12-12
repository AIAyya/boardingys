from django import forms

from journal.models import Ride
from journal.services import rider_name
from trips.services import can_access_trip, friends_for


class MasterSkillForm(forms.Form):
    ride = forms.ModelChoiceField(label="Каталка", queryset=Ride.objects.none(), required=False, empty_label="Без привязки")
    shared_with_trip = forms.BooleanField(label="Поделиться навыком с участниками поездки", required=False)

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["ride"].queryset = (
            Ride.objects.filter(participations__user=user)
            .select_related("trip")
            .order_by("-date", "-pk")
        )

    def clean(self):
        cleaned = super().clean()
        ride = cleaned.get("ride")
        if cleaned.get("shared_with_trip") and (not ride or not ride.trip or not can_access_trip(self.user, ride.trip)):
            self.add_error("shared_with_trip", "Выбери каталку из поездки, в которой ты участвуешь.")
        return cleaned


class WitnessChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return rider_name(obj)


class RequestWitnessForm(forms.Form):
    friend = WitnessChoiceField(label="Друг", queryset=None, empty_label="Выбрать друга")

    def __init__(self, user, skill, *args, **kwargs):
        super().__init__(*args, **kwargs)
        friends = friends_for(user).exclude(pk__in=skill.witnesses.filter(requested=True).values("witness_id"))
        self.fields["friend"].queryset = friends.order_by("first_name", "username")
