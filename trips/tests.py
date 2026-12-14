from datetime import date
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from journal.models import Participation, Ride
from progression.catalog import SKILLS
from progression.models import RiderSkill, SkillWitness

from .models import Friendship, Invitation, Trip, TripMembership
from .services import are_friends, connect_friends


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class TripsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user("organizer", first_name="Саша")
        cls.rider = users.create_user("rider", first_name="Лена")
        cls.second_rider = users.create_user("another", first_name="Миша")
        cls.outsider = users.create_user("outsider", first_name="Никита")
        for user in (cls.owner, cls.rider, cls.second_rider, cls.outsider):
            user.rider.onboarded = True
            user.rider.save(update_fields=["onboarded"])
        cls.trip = Trip.objects.create(
            owner=cls.owner, name="Закрытая поездка", resort="Секретный склон"
        )
        TripMembership.objects.create(trip=cls.trip, user=cls.owner)

    def test_creation_registers_owner_and_validates_dates(self):
        self.client.force_login(self.owner)
        url = reverse("trips:trip_create")
        invalid = self.client.post(
            url, {"name": "Поездка", "start_date": "2027-01-03", "end_date": "2027-01-01"}
        )
        self.assertIn("end_date", invalid.context["form"].errors)
        self.assertFalse(Trip.objects.filter(name="Поездка").exists())

        created = self.client.post(url, {"name": "Весенняя поездка"})
        trip = Trip.objects.get(name="Весенняя поездка")
        self.assertRedirects(created, trip.get_absolute_url())
        self.assertTrue(trip.memberships.filter(user=self.owner).exists())
        self.assertContains(self.client.get(reverse("trips:trip_list")), trip.name)

    def test_only_members_see_trip_and_only_owner_manages_link(self):
        self.client.force_login(self.owner)
        create_url = reverse("trips:create_trip_invite", args=[self.trip.pk])
        self.assertEqual(self.client.get(create_url).status_code, 405)
        self.client.post(create_url)
        self.client.post(create_url)
        invitation = Invitation.objects.get(trip=self.trip, revoked_at__isnull=True)
        self.assertContains(
            self.client.get(self.trip.get_absolute_url()), invitation.get_absolute_url()
        )

        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get(reverse("trips:trip_list")), self.trip.name)
        self.assertEqual(self.client.get(self.trip.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.post(create_url).status_code, 404)
        revoke_url = reverse("trips:revoke_invite", args=[invitation.pk])
        self.assertEqual(self.client.post(revoke_url).status_code, 404)

        TripMembership.objects.create(trip=self.trip, user=self.outsider)
        detail = self.client.get(self.trip.get_absolute_url())
        self.assertContains(detail, self.trip.name)
        self.assertNotContains(detail, invitation.get_absolute_url())
        self.assertEqual(self.client.post(create_url).status_code, 404)
        self.assertEqual(self.client.post(revoke_url).status_code, 404)

    def test_trip_link_reusable_and_revocation_blocks_future_joins(self):
        invitation = Invitation.objects.create(creator=self.owner, trip=self.trip)
        path = invitation.get_absolute_url()
        preview = self.client.get(path)
        self.assertContains(preview, "Приглашение в поездку")
        self.assertNotContains(preview, self.trip.name)
        self.assertNotContains(preview, self.trip.resort)

        for rider in (self.rider, self.second_rider, self.rider):
            self.client.force_login(rider)
            self.assertRedirects(self.client.post(path), self.trip.get_absolute_url())
        self.assertEqual(self.trip.memberships.count(), 3)
        self.assertFalse(are_friends(self.owner, self.rider))
        self.assertContains(
            self.client.get(reverse("trips:trip_list")), "Участники · 3"
        )

        self.client.force_login(self.owner)
        self.client.post(reverse("trips:revoke_invite", args=[invitation.pk]))
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.post(path).status_code, 404)
        self.assertFalse(self.trip.memberships.filter(user=self.outsider).exists())
        self.client.force_login(self.rider)
        self.assertContains(self.client.get(self.trip.get_absolute_url()), self.trip.name)

    def test_friend_link_independently_reusable_and_idempotent(self):
        self.client.force_login(self.owner)
        self.client.post(reverse("trips:create_friend_invite"))
        invitation = Invitation.objects.get(creator=self.owner, trip__isnull=True)
        self.client.post(invitation.get_absolute_url())
        self.assertFalse(Friendship.objects.exists())

        friends_url = reverse("trips:friends")
        for rider in (self.rider, self.second_rider, self.rider):
            self.client.force_login(rider)
            self.assertRedirects(self.client.post(invitation.get_absolute_url()), friends_url)
            self.assertTrue(are_friends(rider, self.owner))
        self.assertEqual(Friendship.objects.count(), 2)
        self.assertEqual(self.trip.memberships.count(), 1)

        self.client.force_login(self.owner)
        self.client.post(reverse("trips:revoke_invite", args=[invitation.pk]))
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.post(invitation.get_absolute_url()).status_code, 404)
        self.assertFalse(are_friends(self.outsider, self.owner))

    def test_signup_and_onboarding_return_to_invitation_for_explicit_acceptance(self):
        invitation = Invitation.objects.create(creator=self.owner, trip=self.trip)
        path = invitation.get_absolute_url()
        query = urlencode({"next": path})
        register_url = reverse("accounts:register")
        onboarding_url = reverse("accounts:onboarding")
        self.assertContains(self.client.get(path), f"{register_url}?{query}")
        self.assertContains(self.client.get(path), f"{reverse('accounts:login')}?{query}")

        registered = self.client.post(
            register_url,
            {
                "first_name": "Аня",
                "username": "new-rider",
                "password1": "Blue-ridge!8126",
                "password2": "Blue-ridge!8126",
                "next": path,
            },
        )
        self.assertRedirects(registered, f"{onboarding_url}?{query}", fetch_redirect_response=False)
        answered = self.client.post(
            onboarding_url,
            {"experience": 1, "technique": 1, "terrain": 1, "next": path, "via_chat": "1"},
            follow=True,
        )
        self.assertRedirects(answered, path)
        self.assertContains(answered, "Принять приглашение")
        self.assertFalse(self.trip.memberships.filter(user__username="new-rider").exists())
        self.assertRedirects(self.client.post(path), self.trip.get_absolute_url())
        self.assertTrue(self.trip.memberships.filter(user__username="new-rider").exists())
        self.assertFalse(self.client.get(reverse("dashboard")).context["offer_buddy_tour"])

    def test_trip_ride_feed_profile_and_teammate_witness(self):
        TripMembership.objects.create(trip=self.trip, user=self.rider)
        ride = Ride.objects.create(
            trip=self.trip, owner=self.owner, date=date(2026, 12, 9), place="Северный склон"
        )
        private_ride = Ride.objects.create(
            owner=self.owner, date=ride.date, place="Личная каталка владельца"
        )
        Participation.objects.create(ride=ride, user=self.owner, minutes=120)
        Participation.objects.create(ride=private_ride, user=self.owner, minutes=180)
        ride.mentioned_friends.add(self.rider)
        skill = RiderSkill.objects.create(
            user=self.owner,
            slug=SKILLS[0].slug,
            status=RiderSkill.Status.MASTERED,
            mastered_at=timezone.now(),
            ride=ride,
            shared_with_trip=True,
        )
        for definition in [definition for definition in SKILLS if definition.level == 1][1:3]:
            RiderSkill.objects.create(
                user=self.owner, slug=definition.slug, status=RiderSkill.Status.MASTERED
            )
        profile_url = reverse("trips:rider_profile", args=[self.owner.pk])
        confirm_url = reverse("progression:confirm", args=[skill.pk])
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(profile_url).status_code, 404)
        self.assertEqual(self.client.post(confirm_url, {"return_to": "trip"}).status_code, 404)

        self.client.force_login(self.rider)
        trip_url = self.trip.get_absolute_url()
        join_url = reverse("journal:join", args=[ride.pk])
        feed = self.client.get(trip_url)
        self.assertContains(feed, ride.place)
        self.assertNotContains(feed, private_ride.place)
        self.assertNotContains(feed, "5 ч")
        self.assertContains(feed, "2 ч")
        self.assertContains(feed, join_url)
        self.assertContains(feed, confirm_url)
        profile = self.client.get(profile_url)
        self.assertContains(profile, "5 ч")
        self.assertContains(profile, "Уровень 2")

        self.assertRedirects(
            self.client.post(join_url, {"hours": "3:15"}),
            ride.get_absolute_url(),
            fetch_redirect_response=False,
        )
        self.assertEqual(ride.participations.get(user=self.rider).minutes, 195)
        self.assertEqual(ride.participations.get(user=self.owner).minutes, 120)
        self.assertContains(self.client.get(trip_url), "Моё время · 3 ч 15 мин")

        self.assertFalse(are_friends(self.owner, self.rider))
        self.assertRedirects(self.client.post(confirm_url, {"return_to": "trip"}), trip_url)
        self.assertTrue(SkillWitness.objects.filter(skill=skill, witness=self.rider).exists())
        self.assertContains(self.client.get(trip_url), "Подтверждено вами")

        connect_friends(self.owner, self.rider)
        connect_friends(self.owner, self.second_rider)
        self.assertContains(self.client.get(reverse("trips:friends")), "5 ч")
