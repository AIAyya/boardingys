from django.contrib.auth import get_user_model
from django.db.models import Count, Exists, OuterRef, Q, Sum

from .models import Friendship, Trip, TripMembership


def visible_trips(user):
    if not user.is_authenticated:
        return Trip.objects.none()
    membership = TripMembership.objects.filter(trip_id=OuterRef("pk"), user=user)
    return Trip.objects.filter(Q(owner=user) | Exists(membership))


def can_access_trip(user, trip):
    if not user.is_authenticated:
        return False
    return trip.owner_id == user.pk or trip.memberships.filter(user=user).exists()


def friends_for(user):
    users = get_user_model().objects.all()
    if not user.is_authenticated:
        return users.none()
    friendship = Friendship.objects.filter(
        Q(first_user=user, second_user_id=OuterRef("pk"))
        | Q(second_user=user, first_user_id=OuterRef("pk"))
    )
    return users.filter(Exists(friendship))


def are_friends(user, other_user):
    if not user.is_authenticated or not other_user.is_authenticated or user == other_user:
        return False
    first_id, second_id = sorted([user.pk, other_user.pk])
    return Friendship.objects.filter(first_user_id=first_id, second_user_id=second_id).exists()


def can_witness_trip(user, other_user, trip_id):
    if not user.is_authenticated or not other_user.is_authenticated or user == other_user:
        return False
    return TripMembership.objects.filter(
        trip_id=trip_id, user_id__in=[user.pk, other_user.pk]
    ).count() == 2


def connect_friends(user, other_user):
    first_id, second_id = sorted([user.pk, other_user.pk])
    return Friendship.objects.get_or_create(first_user_id=first_id, second_user_id=second_id)


def shared_trips(user, other_user):
    membership = TripMembership.objects.filter(trip_id=OuterRef("pk"), user=other_user)
    return visible_trips(user).filter(Q(owner=other_user) | Exists(membership))


def with_riding_stats(users, *, trip=None):
    participation_scope = Q(ride_participations__ride__trip=trip) if trip else Q()
    return users.annotate(
        session_count=Count("ride_participations", filter=participation_scope),
        total_minutes=Sum("ride_participations__minutes", filter=participation_scope, default=0),
    )
