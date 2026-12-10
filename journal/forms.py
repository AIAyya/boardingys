import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import GearSetup, Participation, Ride
from .services import rider_name


DATE_FORMATS = (
    ('%d.%m.%Y', Ride.DatePrecision.DAY),
    ('%Y-%m-%d', Ride.DatePrecision.DAY),
    ('%m.%Y', Ride.DatePrecision.MONTH),
    ('%Y-%m', Ride.DatePrecision.MONTH),
)


class RideDateField(forms.CharField):
    def clean(self, value):
        value = super().clean(value)
        if not value:
            return None
        for date_format, precision in DATE_FORMATS:
            try:
                day = datetime.strptime(value, date_format).date()
            except ValueError:
                continue
            if not 2 <= day.year <= 9998:
                raise ValidationError('Год должен быть между 2 и 9998.')
            return day, precision
        raise ValidationError('Укажите день в формате ДД.ММ.ГГГГ или месяц в формате ММ.ГГГГ.')


class RideHoursField(forms.CharField):
    def clean(self, value):
        value = super().clean(value)
        if not value:
            return None
        if match := re.fullmatch(r'(\d{1,2}):([0-5]\d)', value):
            minutes = int(match[1]) * 60 + int(match[2])
        elif match := re.fullmatch(r'(?:(\d{1,2})\s*(?:ч|h)\.?\s*)?(\d{1,2})\s*(?:мин|m)\.?', value, re.I):
            minutes = int(match[1] or 0) * 60 + int(match[2])
        else:
            value = re.sub(r'\s*(?:ч|h)\.?$', '', value, flags=re.I)
            try:
                hours = Decimal(value.replace(',', '.'))
                if not hours.is_finite() or not 0 < hours <= 24:
                    raise InvalidOperation
                minutes = int((hours * 60).quantize(Decimal(1), rounding=ROUND_HALF_UP))
            except InvalidOperation:
                raise ValidationError('Укажите часы числом или в формате Ч:ММ.') from None
        if not 1 <= minutes <= 1440:
            raise ValidationError('Укажите время от 1 минуты до 24 часов.')
        return minutes


def format_for_input(minutes):
    hours, rest = divmod(minutes, 60)
    return f'{hours}:{rest:02d}' if rest else str(hours)


class FriendChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return f'{rider_name(obj)} · @{obj.get_username()}' if obj.get_short_name() else f'@{obj.get_username()}'


class CompanionCheckboxes(forms.CheckboxSelectMultiple):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        person_id = value.instance.pk
        option['attrs']['data-companion'] = 'friend' if person_id in self.friend_ids else 'member'
        option['attrs']['data-trips'] = ','.join(map(str, self.member_trips[person_id]))
        return option


class ParticipationForm(forms.ModelForm):
    hours = RideHoursField(
        label='Ваше время на склоне', max_length=12,
        widget=forms.TextInput(attrs={'placeholder': '2,5 или 2:30', 'inputmode': 'decimal'}),
    )

    class Meta:
        model = Participation
        fields = ('hours', 'gear_setup')
        labels = {'gear_setup': 'Сетап'}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        setup_qs = GearSetup.objects.filter(owner=user)
        if self.instance.pk:
            self.initial['hours'] = format_for_input(self.instance.minutes)
            setup_qs = setup_qs.filter(archived=False) | setup_qs.filter(pk=self.instance.gear_setup_id)
        else:
            setup_qs = setup_qs.filter(archived=False)
        self.fields['gear_setup'].queryset = setup_qs
        self.fields['gear_setup'].empty_label = 'Без сетапа'

    def save(self, *, ride, commit=True):
        previous_setup = self.initial.get('gear_setup')
        item = super().save(commit=False)
        item.ride = ride
        item.user = self.user
        item.minutes = self.cleaned_data['hours']
        if not item.pk or previous_setup != item.gear_setup_id:
            item.gear_snapshot = item.gear_setup.snapshot() if item.gear_setup_id else {}
        if commit:
            item.save()
        return item


class RideForm(forms.ModelForm):
    ride_date = RideDateField(
        label='Дата катания', max_length=10,
        widget=forms.TextInput(attrs={'placeholder': 'ДД.ММ.ГГГГ или ММ.ГГГГ'}),
        help_text='Если точный день неизвестен, укажите только месяц и год.',
    )
    mentioned_friends = FriendChoiceField(
        label='Отметить участников', queryset=get_user_model().objects.none(),
        widget=CompanionCheckboxes, required=False,
    )

    class Meta:
        model = Ride
        fields = ('place', 'ride_date', 'trip', 'mentioned_friends', 'companions', 'coach', 'notes')
        labels = {'trip': 'Поездка'}
        widgets = {
            'place': forms.TextInput(attrs={'placeholder': 'Название курорта или склона'}),
            'companions': forms.TextInput(attrs={'placeholder': 'Имена через запятую'}),
            'notes': forms.Textarea(attrs={'rows': 4, 'placeholder': 'Что получилось или что стоит попробовать в следующий раз?'}),
        }

    def __init__(self, *args, user, **kwargs):
        from trips.models import TripMembership
        from trips.services import friends_for, visible_trips

        super().__init__(*args, **kwargs)
        self.user = user
        trips = visible_trips(user)
        self.fields['trip'].queryset = trips
        self.fields['trip'].empty_label = 'Без поездки'
        self.fixed_trip_id = self.instance.trip_id
        if self.instance.pk:
            self.fields.pop('trip')
            date_format = '%m.%Y' if self.instance.date_precision == Ride.DatePrecision.MONTH else '%d.%m.%Y'
            self.initial['ride_date'] = self.instance.date.strftime(date_format)
            if self.fixed_trip_id and not trips.filter(pk=self.fixed_trip_id).exists():
                self.fields.pop('mentioned_friends')
                return
        elif not self.is_bound:
            self.initial.setdefault('ride_date', timezone.localdate().strftime('%d.%m.%Y'))
        self.friend_ids = set(friends_for(user).values_list('pk', flat=True))
        self.member_trips = defaultdict(set)
        memberships = TripMembership.objects.filter(trip__in=trips).exclude(user=user)
        for person_id, trip_id in memberships.values_list('user_id', 'trip_id'):
            self.member_trips[person_id].add(trip_id)
        mentions = self.fields['mentioned_friends']
        mentions.queryset = get_user_model().objects.filter(pk__in=self.friend_ids.union(self.member_trips)).order_by('username')
        mentions.widget.friend_ids = self.friend_ids
        mentions.widget.member_trips = self.member_trips

    def clean(self):
        data = super().clean()
        trip_id = data['trip'].pk if data.get('trip') else self.fixed_trip_id
        submitted_trip = self.data.get(self.add_prefix('trip'))
        if self.instance.pk and submitted_trip is not None and submitted_trip != str(trip_id or ''):
            raise ValidationError('Поездка закрепляется при создании катания.')
        friends = data.get('mentioned_friends')
        if friends and trip_id and any(trip_id not in self.member_trips[person.pk] for person in friends):
            self.add_error('mentioned_friends', 'Выберите участников этой поездки.')
        elif friends and not trip_id and any(person.pk not in self.friend_ids for person in friends):
            self.add_error('mentioned_friends', 'Если поездка не выбрана, отметьте друзей из своего списка.')
        return data

    def save(self, commit=True):
        ride = super().save(commit=False)
        ride.owner = self.user
        ride.date, ride.date_precision = self.cleaned_data['ride_date']
        if commit:
            ride.save()
            self.save_m2m()
        return ride


class GearSetupForm(forms.ModelForm):
    class Meta:
        model = GearSetup
        fields = GearSetup.SNAPSHOT_FIELDS
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'Например, для трассы'}),
            'board': forms.TextInput(attrs={'placeholder': 'Марка, модель и ростовка'}),
            'notes': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_name(self):
        name = self.cleaned_data['name']
        duplicates = GearSetup.objects.filter(owner=self.user, name=name).exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise ValidationError('Сетап с таким названием уже есть.')
        return name

    def save(self, commit=True):
        self.instance.owner = self.user
        return super().save(commit=commit)


class ImportForm(forms.Form):
    fallback_place = forms.CharField(label='Курорт для строк без места', max_length=160, required=False)
    text = forms.CharField(label='Текст заметок', max_length=50000, widget=forms.Textarea(attrs={'rows': 11}))
