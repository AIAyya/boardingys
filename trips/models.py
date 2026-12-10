import secrets

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.urls import reverse


def invite_token():
    return secrets.token_urlsafe(32)


class Trip(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="owned_trips",
    )
    name = models.CharField(max_length=100)
    resort = models.CharField(max_length=100, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(start_date__isnull=True)
                | Q(end_date__isnull=True)
                | Q(start_date__lte=F("end_date")),
                name="trips_dates_in_order",
            ),
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("trips:trip_detail", args=[self.pk])


class TripMembership(models.Model):
    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="trip_memberships",
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["trip", "user"], name="trips_one_membership"),
        ]


class Friendship(models.Model):
    first_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friendships_as_first",
    )
    second_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friendships_as_second",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["first_user", "second_user"], name="trips_one_friendship"
            ),
            models.CheckConstraint(
                condition=Q(first_user__lt=F("second_user")),
                name="trips_friendship_sorted_pair",
            ),
        ]


class Invitation(models.Model):
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="boarding_invitations",
    )
    trip = models.ForeignKey(
        Trip,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="invitations",
    )
    token = models.CharField(max_length=43, unique=True, default=invite_token, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["creator"],
                condition=Q(trip__isnull=True, revoked_at__isnull=True),
                name="trips_one_active_friend_invite",
            ),
            models.UniqueConstraint(
                fields=["trip"],
                condition=Q(trip__isnull=False, revoked_at__isnull=True),
                name="trips_one_active_trip_invite",
            ),
        ]

    def get_absolute_url(self):
        return reverse("trips:invite", args=[self.token])
