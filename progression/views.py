from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from trips.services import can_access_trip

from .catalog import SKILLS_BY_SLUG, TRACKS
from .forms import MasterSkillForm, RequestWitnessForm
from .models import RiderSkill, SkillWitness
from .services import can_confirm_skill, pending_witnesses, progress_snapshot, roadmap


@login_required
@require_http_methods(["GET"])
def index(request):
    summary, records, rewards, challenges = progress_snapshot(request.user)
    return render(request, "progression/index.html", {
        "progress": summary,
        "tracks": roadmap(records, summary["next_skill_slug"]),
        "rewards": rewards,
        "challenges": challenges,
        "witnesses": pending_witnesses(request.user),
    })


@login_required
@require_http_methods(["GET", "POST"])
def skill(request, slug):
    definition = SKILLS_BY_SLUG.get(slug)
    if not definition:
        raise Http404

    user = request.user
    skills = RiderSkill.objects.filter(user=user, slug=slug)
    record = skills.select_related("ride__trip").first()
    mastered = record and record.status == RiderSkill.Status.MASTERED
    can_share = mastered and record.mastered_at is not None
    trip = record.ride.trip if can_share and record.ride_id else None
    trip_visible = trip and can_access_trip(user, trip)
    master_form = None if mastered else MasterSkillForm(user, initial={"ride": request.GET.get("ride")})
    witness_form = RequestWitnessForm(user, record) if can_share else None

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "start" and not mastered:
            skills.get_or_create(user=user, slug=slug, defaults={"status": RiderSkill.Status.WORKING})
            messages.success(request, "Навык добавлен в работу.")
            return redirect("progression:skill", slug=slug)
        if action == "master" and not mastered:
            master_form = MasterSkillForm(user, request.POST)
            if master_form.is_valid():
                with transaction.atomic():
                    record, _ = skills.select_for_update().get_or_create(
                        user=user, slug=slug, defaults={"status": RiderSkill.Status.WORKING},
                    )
                    if record.status != RiderSkill.Status.MASTERED:
                        record.status = RiderSkill.Status.MASTERED
                        record.mastered_at = timezone.now()
                        record.ride = master_form.cleaned_data["ride"]
                        record.shared_with_trip = master_form.cleaned_data["shared_with_trip"]
                        record.save(update_fields=["status", "mastered_at", "ride", "shared_with_trip"])
                messages.success(request, "Навык отмечен как освоенный.")
                return redirect("progression:skill", slug=slug)
        elif action == "witness" and can_share:
            witness_form = RequestWitnessForm(user, record, request.POST)
            if witness_form.is_valid():
                SkillWitness.objects.update_or_create(
                    skill=record, witness=witness_form.cleaned_data["friend"], defaults={"requested": True},
                )
                messages.success(request, "Друг увидит запрос в разделе подтверждений.")
                return redirect("progression:skill", slug=slug)
        elif action == "trip-sharing" and trip_visible:
            record.shared_with_trip = request.POST.get("share") == "on"
            record.save(update_fields=["shared_with_trip"])
            messages.success(request, "Настройки доступа для поездки сохранены.")
            return redirect("progression:skill", slug=slug)
        elif action in {"start", "master"} and mastered:
            return redirect("progression:skill", slug=slug)
        elif action != "master":
            raise Http404

    return render(request, "progression/skill.html", {
        "definition": definition,
        "track": dict(TRACKS)[definition.track],
        "record": record,
        "mastered": mastered,
        "master_form": master_form,
        "witness_form": witness_form,
        "has_available_friends": witness_form and witness_form.fields["friend"].queryset.exists(),
        "witnesses": record.witnesses.select_related("witness").order_by("-confirmed_at", "pk") if can_share else (),
        "trip_visible": trip_visible,
    })


@login_required
@require_POST
@transaction.atomic
def confirm(request, pk):
    record = get_object_or_404(
        RiderSkill.objects.select_for_update().filter(slug__in=SKILLS_BY_SLUG),
        pk=pk,
    )
    witness = record.witnesses.filter(witness=request.user).first()
    if not can_confirm_skill(request.user, record, witness):
        raise Http404
    if not witness:
        witness, _ = record.witnesses.get_or_create(witness=request.user)
    if witness.confirmed_at is None:
        witness.confirmed_at = timezone.now()
        witness.save(update_fields=["confirmed_at"])
    messages.success(request, "Подтверждение сохранено.")
    if request.POST.get("return_to") == "trip" and record.shared_with_trip and record.ride_id:
        trip = record.ride.trip
        if trip and can_access_trip(request.user, trip):
            return redirect(trip)
    return redirect(reverse("progression:index") + "#witnesses")
