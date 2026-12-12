from datetime import timedelta

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import Rider
from journal.models import Participation, Ride
from journal.services import rider_name
from trips.services import are_friends, can_witness_trip, friends_for

from .catalog import SKILLS, SKILLS_BY_SLUG, TRACKS
from .models import RiderSkill, SkillWitness


SKILLS_TO_ADVANCE = 3
MAX_HOURS_BONUS = 10
MINUTES_FOR_MAX_BONUS = 20 * 60
LEVEL_NAMES = dict(Rider.LEVELS)


def mark_preowned_skills(user, slugs):
    RiderSkill.objects.bulk_create(
        [
            RiderSkill(user=user, slug=slug, status=RiderSkill.Status.MASTERED)
            for slug in slugs
            if slug in SKILLS_BY_SLUG
        ],
        ignore_conflicts=True,
    )


def _level_summary(assessed_level, records, minutes):
    mastered = {slug for slug, record in records.items() if record.status == RiderSkill.Status.MASTERED}
    mastered_by_level = {level: 0 for level in LEVEL_NAMES}
    for skill in SKILLS:
        if skill.slug in mastered:
            mastered_by_level[skill.level] += 1

    max_level = max(LEVEL_NAMES)
    level = assessed_level
    while level < max_level and mastered_by_level[level] >= SKILLS_TO_ADVANCE:
        level += 1

    technical_count = mastered_by_level[level]
    hours_bonus = min(MAX_HOURS_BONUS, minutes * MAX_HOURS_BONUS // MINUTES_FOR_MAX_BONUS)
    technical_percent = min(90, 90 * technical_count // SKILLS_TO_ADVANCE)
    percent = 100 if technical_count >= SKILLS_TO_ADVANCE else technical_percent + hours_bonus
    candidates = [skill for skill in SKILLS if skill.level <= level and skill.slug not in mastered]
    next_skill = max(
        candidates,
        key=lambda skill: (skill.level, skill.slug in records),
        default=None,
    )
    return {
        "level": level,
        "level_name": LEVEL_NAMES[level],
        "next_level_name": LEVEL_NAMES.get(level + 1),
        "percent": percent,
        "mastered_count": len(mastered),
        "next_skill": next_skill.title if next_skill else "Все доступные навыки освоены",
        "next_skill_slug": next_skill.slug if next_skill else "",
        "hours_bonus": hours_bonus,
        "technical_count": min(SKILLS_TO_ADVANCE, technical_count),
        "technical_goal": SKILLS_TO_ADVANCE,
        "hours": round(minutes / 60, 1),
    }


def _activity_summary(sessions, records):
    today = timezone.localdate()
    new_skills = sum(record.mastered_at is not None for record in records.values())
    exact_dates = {
        date for date, precision, _ in sessions if precision == Ride.DatePrecision.DAY and date <= today
    }
    active_weeks = {date - timedelta(days=date.weekday()) for date in exact_dates}
    regular = any(
        week - timedelta(weeks=1) in active_weeks and week - timedelta(weeks=2) in active_weeks
        for week in active_weeks
    )
    month_rides = sum(today.replace(day=1) <= date <= today for date, _, _ in sessions)
    rewards = [
        {"title": "Первые следы", "description": "Добавить первую каталку в журнал", "earned": bool(sessions), "icon": "track"},
        {"title": "В ритме", "description": "Записать каталки с точными датами три недели подряд", "earned": regular, "icon": "rhythm"},
        {"title": "Новый приём", "description": "Отметить новый освоенный навык", "earned": new_skills > 0, "icon": "skill"},
    ]
    challenges = [
        {
            "title": "Три каталки за месяц",
            "description": "Запиши три каталки в календарном месяце.",
            "current": min(month_rides, 3),
            "goal": 3,
        },
        {
            "title": "Два новых навыка",
            "description": "Отметь два навыка, освоенных после анкеты.",
            "current": min(new_skills, 2),
            "goal": 2,
        },
    ]
    for challenge in challenges:
        challenge["percent"] = 100 * challenge["current"] // challenge["goal"]
        challenge["completed"] = challenge["current"] == challenge["goal"]
    return rewards, challenges


def progress_snapshot(user):
    skills = user.rider_skills.filter(slug__in=SKILLS_BY_SLUG).annotate(
        confirmed_count=Count("witnesses", filter=Q(witnesses__confirmed_at__isnull=False)),
    )
    records = {record.slug: record for record in skills}
    sessions = list(
        Participation.objects.filter(user=user)
        .values_list("ride__date", "ride__date_precision", "minutes")
    )
    minutes = sum(minutes for _, _, minutes in sessions)
    assessed_level = getattr(getattr(user, "rider", None), "level", 1)
    summary = _level_summary(assessed_level, records, minutes)
    rewards, challenges = _activity_summary(sessions, records)
    return summary, records, rewards, challenges


def dashboard_progress(user):
    summary, _, _, challenges = progress_snapshot(user)
    active = next((challenge for challenge in challenges if not challenge["completed"]), challenges[0])
    return {
        **summary,
        "challenge_title": active["title"],
        "challenge_current": active["current"],
        "challenge_goal": active["goal"],
    }


def roadmap(records, next_skill_slug):
    tracks = []
    for track_slug, track_title in TRACKS:
        skills = []
        for skill in SKILLS:
            if skill.track != track_slug:
                continue
            record = records.get(skill.slug)
            skills.append(
                {
                    "definition": skill,
                    "status": record.status if record else "future",
                    "status_label": record.get_status_display() if record else "Впереди",
                    "is_next": skill.slug == next_skill_slug,
                    "confirmed_count": record.confirmed_count if record else 0,
                }
            )
        tracks.append({"slug": track_slug, "title": track_title, "skills": skills})
    return tracks


def pending_witnesses(user):
    invites = (
        SkillWitness.objects.filter(
            witness=user,
            requested=True,
            skill__user__in=friends_for(user),
            skill__mastered_at__isnull=False,
        )
        .select_related("skill__user")
        .order_by("confirmed_at", "-skill__mastered_at")
    )
    return [
        {
            "title": SKILLS_BY_SLUG[invite.skill.slug].title,
            "rider_name": rider_name(invite.skill.user),
            "date": invite.skill.mastered_at,
            "confirmed": invite.confirmed_at is not None,
            "confirmation_url": reverse("progression:confirm", args=[invite.skill_id]),
        }
        for invite in invites
        if invite.skill.slug in SKILLS_BY_SLUG
    ]


def can_confirm_skill(user, record, witness):
    if user.pk == record.user_id or record.mastered_at is None or record.status != RiderSkill.Status.MASTERED:
        return False
    if witness and witness.requested and are_friends(user, record.user):
        return True
    trip_id = record.ride.trip_id if record.ride_id else None
    return bool(record.shared_with_trip and trip_id and can_witness_trip(user, record.user, trip_id))


def trip_milestones(trip, user):
    member_ids = set(trip.memberships.values_list("user_id", flat=True))
    if user.pk not in member_ids:
        return []
    records = (
        RiderSkill.objects.filter(
            ride__trip=trip,
            user_id__in=member_ids,
            status=RiderSkill.Status.MASTERED,
            mastered_at__isnull=False,
            shared_with_trip=True,
            slug__in=SKILLS_BY_SLUG,
        )
        .select_related("ride", "user")
        .order_by("-mastered_at")
    )
    confirmed_ids = set(
        SkillWitness.objects.filter(skill__in=records, witness=user, confirmed_at__isnull=False)
        .values_list("skill_id", flat=True)
    )
    return [
        {
            "title": SKILLS_BY_SLUG[record.slug].title,
            "rider_name": rider_name(record.user),
            "date": record.mastered_at,
            "ride_url": record.ride.get_absolute_url(),
            "confirmation_url": reverse("progression:confirm", args=[record.pk]) if record.user_id != user.pk else "",
            "confirmed": record.pk in confirmed_ids,
        }
        for record in records
    ]
