from datetime import date

from django.db.models import Count, Exists, IntegerField, OuterRef, Q, Subquery, Sum
from django.utils import timezone

from .models import GearSetup, Participation, Ride


def season_year(day):
    return day.year if day.month >= 10 else day.year - 1


def season_range(year):
    return date(year, 10, 1), date(year + 1, 10, 1)


def duration_label(minutes):
    hours, remainder = divmod(minutes, 60)
    if hours and remainder:
        return f'{hours} ч {remainder} мин'
    if hours:
        return f'{hours} ч'
    return f'{remainder} мин'


def rider_name(user):
    return user.get_short_name() or user.get_username()


def journal_entries(user):
    return (
        Participation.objects.filter(user=user)
        .select_related('ride', 'ride__owner', 'ride__trip')
        .prefetch_related('ride__mentioned_friends')
        .order_by('-ride__date', '-ride_id')
    )


def ride_companions(ride, viewer):
    names = [rider_name(friend) for friend in ride.mentioned_friends.all() if friend.pk != viewer.pk]
    if viewer.pk != ride.owner_id:
        names.insert(0, rider_name(ride.owner))
    if ride.companions:
        names.append(ride.companions)
    return ', '.join(names)


def visible_rides(user):
    from trips.services import friends_for, visible_trips

    friendship = Q(owner__in=friends_for(user), trip__isnull=True, mentioned_friends=user)
    return Ride.objects.filter(
        Q(owner=user) | Q(participations__user=user) | friendship | Q(trip__in=visible_trips(user)),
    ).distinct()


def pending_rides(user):
    from trips.services import friends_for, visible_trips

    return (
        Ride.objects.filter(mentioned_friends=user)
        .filter(Q(trip__isnull=True, owner__in=friends_for(user)) | Q(trip__in=visible_trips(user)))
        .exclude(participations__user=user)
        .select_related('owner', 'trip')
    )


def visible_trip_rides(trip, user):
    from trips.services import can_access_trip

    if not can_access_trip(user, trip):
        return Ride.objects.none()
    personal = Participation.objects.filter(ride_id=OuterRef('pk'), user=user).values('minutes')
    mentions = Ride.objects.filter(pk=OuterRef('pk'), mentioned_friends=user)
    return trip.rides.select_related('owner').annotate(
        personal_minutes=Subquery(personal[:1], output_field=IntegerField()),
        can_join=Exists(mentions) & ~Exists(personal),
    )


def dashboard_summary(user, *, year=None):
    if year is None:
        year = season_year(timezone.localdate())
    start, end = season_range(year)
    entries = journal_entries(user)
    in_season = Q(ride__date__gte=start, ride__date__lt=end)
    stats = entries.aggregate(
        total_minutes=Sum('minutes', default=0),
        count=Count('pk'),
        season_minutes=Sum('minutes', filter=in_season, default=0),
        season_count=Count('pk', filter=in_season),
    )
    stats['minutes'] = stats.pop('total_minutes')
    stats['setup_count'] = GearSetup.objects.filter(owner=user, archived=False).count()
    stats['season'] = f'{year}/{year + 1}'
    stats['latest'] = [
        {
            'place': item.ride.place,
            'label': item.ride.date_label,
            'minutes': item.minutes,
            'duration': item.duration_label,
            'url': item.ride.get_absolute_url(),
            'companions': ride_companions(item.ride, user),
        }
        for item in entries[:5]
    ]
    return stats
