from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_http_methods, require_safe

from .forms import TripForm
from .models import Invitation, Trip, TripMembership
from .services import (
    are_friends,
    can_access_trip,
    connect_friends,
    friends_for,
    shared_trips,
    visible_trips,
    with_riding_stats,
)


@login_required
@require_safe
def trip_list(request):
    trips = visible_trips(request.user).annotate(member_count=Count("memberships"))
    return render(request, "trips/list.html", {"trips": trips})


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def trip_create(request):
    form = TripForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            trip = form.save(commit=False)
            trip.owner = request.user
            trip.save()
            TripMembership.objects.create(trip=trip, user=request.user)
        messages.success(request, "Поездка создана.")
        return redirect(trip)
    return render(request, "trips/form.html", {"form": form})


@login_required
@require_safe
def trip_detail(request, pk):
    from journal.services import visible_trip_rides
    from progression.services import trip_milestones

    trip = get_object_or_404(visible_trips(request.user).select_related("owner"), pk=pk)
    members = list(
        with_riding_stats(
            get_user_model().objects.filter(trip_memberships__trip=trip), trip=trip
        ).order_by("first_name", "username")
    )
    is_owner = trip.owner_id == request.user.pk
    context = {
        "trip": trip,
        "members": members,
        "own_stats": next((member for member in members if member.pk == request.user.pk), None),
        "is_owner": is_owner,
        "rides": visible_trip_rides(trip, request.user),
        "milestones": trip_milestones(trip, request.user),
    }
    if is_owner:
        context.update(invite_context(request, creator=request.user, trip=trip))
    return render(request, "trips/detail.html", context)


@login_required
@require_safe
def friends(request):
    members = with_riding_stats(friends_for(request.user)).order_by("first_name", "username")
    context = {"members": members}
    context.update(invite_context(request, creator=request.user, trip=None))
    return render(request, "trips/friends.html", context)


@login_required
@require_safe
def rider_profile(request, pk):
    from progression.services import dashboard_progress

    rider_user = with_riding_stats(get_user_model().objects.filter(pk=pk)).first()
    if rider_user is None:
        return render(request, "trips/private_profile.html", status=404)
    trips = shared_trips(request.user, rider_user)
    if request.user != rider_user and not (
        are_friends(request.user, rider_user) or trips.exists()
    ):
        return render(request, "trips/private_profile.html", status=404)
    return render(
        request,
        "trips/profile.html",
        {"member": rider_user, "trips": trips, "progress": dashboard_progress(rider_user)},
    )


def active_invites():
    return Invitation.objects.filter(revoked_at__isnull=True)


def invite_context(request, **filters):
    invitation = active_invites().filter(**filters).first()
    if invitation is None:
        return {}
    return {
        "active_invitation": invitation,
        "invitation_url": request.build_absolute_uri(invitation.get_absolute_url()),
    }


@login_required
@require_POST
def create_invite(request, pk=None):
    trip = get_object_or_404(Trip, pk=pk, owner=request.user) if pk is not None else None
    active_invites().get_or_create(creator=request.user, trip=trip)
    return redirect(trip or reverse("trips:friends"))


@login_required
@require_POST
def revoke_invite(request, pk):
    invitation = get_object_or_404(
        Invitation.objects.select_related("trip"), pk=pk, creator=request.user
    )
    if invitation.trip_id and invitation.trip.owner_id != request.user.pk:
        return render(request, "trips/invite.html", status=404)
    if active_invites().filter(pk=pk).update(revoked_at=timezone.now()):
        messages.success(request, "Ссылка отозвана.")
    return redirect(invitation.trip or reverse("trips:friends"))


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def invite(request, token):
    next_query = urlencode({"next": request.path})
    login_url = f"{reverse('accounts:login')}?{next_query}"
    register_url = f"{reverse('accounts:register')}?{next_query}"

    if request.method == "POST" and not request.user.is_authenticated:
        return redirect(login_url)

    context = {"login_url": login_url, "register_url": register_url}
    invitation = active_invites().select_related("creator", "trip").filter(token=token).first()
    if (
        request.method != "POST"
        or invitation is None
        or invitation.creator_id == request.user.pk
    ):
        return render_invite(request, invitation, context)

    with transaction.atomic():
        current = active_invites().filter(pk=invitation.pk)
        # A conditional write serializes acceptance with revocation, including on SQLite.
        if not current.update(revoked_at=None):
            return render_invite(request, None, context)
        if invitation.trip_id:
            _, created = TripMembership.objects.get_or_create(
                trip_id=invitation.trip_id, user=request.user
            )
            if created:
                messages.success(request, "Вы присоединились к поездке.")
            return redirect("trips:trip_detail", pk=invitation.trip_id)
        _, created = connect_friends(request.user, invitation.creator)
        if created:
            messages.success(request, "Друг добавлен.")
        return redirect("trips:friends")


def render_invite(request, invitation, context):
    if invitation is None:
        return render(request, "trips/invite.html", context, status=404)
    user = request.user
    is_creator = user.is_authenticated and user.pk == invitation.creator_id
    already_accepted = (
        can_access_trip(user, invitation.trip)
        if invitation.trip_id
        else are_friends(user, invitation.creator)
    )
    context.update(
        invitation=invitation, is_creator=is_creator, already_accepted=already_accepted
    )
    return render(request, "trips/invite.html", context)
