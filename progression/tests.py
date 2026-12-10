from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from journal.models import Participation, Ride
from trips.models import Trip, TripMembership
from trips.services import connect_friends

from .models import RiderSkill, SkillWitness
from .services import dashboard_progress, mark_preowned_skills, progress_snapshot, trip_milestones


class ProgressionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.rider = users.create_user(username="rider")
        cls.friend = users.create_user(username="friend")
        cls.stranger = users.create_user(username="stranger")
        for user in (cls.rider, cls.friend, cls.stranger):
            user.rider.onboarded = True
            user.rider.save(update_fields=["onboarded"])
        cls.skill_url = reverse("progression:skill", args=["edge-stop"])

    def add_ride(self, date=None, *, minutes=120, user=None, trip=None):
        user = user or self.rider
        ride = Ride.objects.create(owner=user, date=date or timezone.localdate(), place="Шерегеш", trip=trip)
        Participation.objects.create(ride=ride, user=user, minutes=minutes)
        return ride

    def test_baseline_and_new_skill_are_distinct(self):
        self.rider.rider.level = 2
        self.rider.rider.save(update_fields=["level"])
        mark_preowned_skills(self.rider, ["edge-stop", "edge-stop", "unknown"])
        self.assertEqual(self.rider.rider_skills.count(), 1)
        self.assertEqual(dashboard_progress(self.rider)["level"], 2)
        self.assertFalse(progress_snapshot(self.rider)[2][2]["earned"])

        self.client.force_login(self.rider)
        url = reverse("progression:skill", args=["linked-turns"])
        self.assertRedirects(self.client.post(url, {"action": "start"}), url)
        roadmap = self.client.get(reverse("progression:index"))
        self.assertContains(roadmap, "В работе")
        self.assertContains(roadmap, "Впереди")
        self.assertContains(roadmap, "Освоен")
        self.assertRedirects(self.client.post(url, {"action": "master"}), url)

        summary, records, rewards, challenges = progress_snapshot(self.rider)
        self.assertEqual(summary["percent"], 30)
        self.assertEqual(summary["mastered_count"], 2)
        self.assertIsNone(records["linked-turns"].ride)
        self.assertTrue(rewards[2]["earned"])
        self.assertEqual(challenges[1]["current"], 1)

    def test_hours_are_personal_capped_and_cannot_advance_a_level(self):
        ride = self.add_ride(minutes=1200, user=self.friend)
        self.assertEqual(dashboard_progress(self.rider)["percent"], 0)
        Participation.objects.create(ride=ride, user=self.rider, minutes=120)
        self.assertEqual(dashboard_progress(self.rider)["percent"], 1)
        self.add_ride(minutes=1440)
        self.assertEqual(dashboard_progress(self.rider)["percent"], 10)
        mark_preowned_skills(self.rider, ["edge-stop", "first-turns"])
        self.assertEqual(dashboard_progress(self.rider)["percent"], 70)
        self.assertEqual(dashboard_progress(self.rider)["level"], 1)
        mark_preowned_skills(self.rider, ["flat-balance"])
        self.assertEqual(dashboard_progress(self.rider)["level"], 2)

    def test_challenges_use_calendar_month_and_achievements_use_logged_weeks(self):
        today = timezone.localdate()
        for offset in (0, 7, 14):
            self.add_ride(date=today - timedelta(days=offset))
        self.add_ride(date=today)
        self.add_ride(date=today)
        self.add_ride(date=today, user=self.friend)
        _, _, rewards, challenges = progress_snapshot(self.rider)
        self.assertTrue(rewards[0]["earned"])
        self.assertTrue(rewards[1]["earned"])
        self.assertEqual(challenges[0]["current"], 3)
        self.assertTrue(challenges[0]["completed"])
        self.assertEqual(dashboard_progress(self.rider)["challenge_title"], "Два новых навыка")

    def test_ride_link_rejects_rides_the_rider_has_not_logged(self):
        ride = self.add_ride(user=self.friend)
        self.client.force_login(self.rider)
        response = self.client.post(self.skill_url, {"action": "master", "ride": ride.pk})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["master_form"].errors.get("ride"))
        self.assertFalse(self.rider.rider_skills.exists())
        Participation.objects.create(ride=ride, user=self.rider, minutes=60)
        response = self.client.post(self.skill_url, {"action": "master", "ride": ride.pk})
        self.assertRedirects(response, self.skill_url)
        self.assertEqual(self.rider.rider_skills.get().ride, ride)

    def test_friend_confirms_once_with_no_extra_progress(self):
        connect_friends(self.rider, self.friend)
        self.client.force_login(self.rider)
        self.client.post(self.skill_url, {"action": "master"})
        self.client.post(self.skill_url, {"action": "witness", "friend": self.friend.pk})
        record = self.rider.rider_skills.get()
        progress_before = dashboard_progress(self.rider)
        url = reverse("progression:confirm", args=[record.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.friend)
        self.assertContains(self.client.get(reverse("progression:index")), "Видел, подтверждаю")
        self.assertEqual(self.client.get(url).status_code, 405)

        self.assertEqual(self.client.post(url).status_code, 302)
        first_confirmed_at = SkillWitness.objects.get(skill=record, witness=self.friend).confirmed_at
        self.assertIsNotNone(first_confirmed_at)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(SkillWitness.objects.get(skill=record, witness=self.friend).confirmed_at, first_confirmed_at)
        self.assertEqual(dashboard_progress(self.rider), progress_before)
        self.client.force_login(self.rider)
        self.assertContains(self.client.get(reverse("progression:index")), "Подтверждения · 1")

    def test_shared_trip_milestone_accepts_teammates_but_not_outsiders_or_the_owner(self):
        trip = Trip.objects.create(name="Выезд", owner=self.rider)
        TripMembership.objects.bulk_create([
            TripMembership(trip=trip, user=user) for user in [self.rider, self.friend]
        ])
        ride = self.add_ride(trip=trip)
        self.client.force_login(self.rider)
        self.assertRedirects(self.client.post(self.skill_url, {"action": "master", "ride": ride.pk}), self.skill_url)
        self.assertEqual(trip_milestones(trip, self.friend), [])
        self.assertRedirects(self.client.post(self.skill_url, {"action": "trip-sharing", "share": "on"}), self.skill_url)
        record = self.rider.rider_skills.get(status=RiderSkill.Status.MASTERED)
        url = reverse("progression:confirm", args=[record.pk])

        self.assertFalse(trip_milestones(trip, self.rider)[0]["confirmation_url"])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.stranger)
        self.assertEqual(trip_milestones(trip, self.stranger), [])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertEqual(trip_milestones(trip, self.friend)[0]["confirmation_url"], url)
        self.client.force_login(self.friend)
        self.assertRedirects(self.client.post(url, {"return_to": "trip"}), trip.get_absolute_url(), fetch_redirect_response=False)
        self.assertTrue(trip_milestones(trip, self.friend)[0]["confirmed"])
        TripMembership.objects.filter(trip=trip, user=self.friend).delete()
        self.assertEqual(trip_milestones(trip, self.friend), [])
        self.assertEqual(self.client.post(url).status_code, 404)
