from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from trips.models import Trip, TripMembership
from trips.services import connect_friends

from .models import GearRevision, GearSetup, ImportedNote, Participation, Ride
from .services import dashboard_summary, visible_trip_rides


class JournalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user('owner', first_name='Райдер')
        cls.friend = users.create_user('companion', first_name='Друг')
        cls.stranger = users.create_user('stranger')
        for user in (cls.owner, cls.friend, cls.stranger):
            user.rider.onboarded = True
            user.rider.save(update_fields=['onboarded'])

    def make_ride(self, **fields):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('journal:new'), {
            'place': 'Учебный склон', 'ride_date': '02.2026', 'hours': '2,5', **fields,
        })
        self.assertEqual(response.status_code, 302)
        return Ride.objects.latest('pk')

    def create_trip(self, name, *other_members):
        trip = Trip.objects.create(name=name, owner=self.owner)
        for user in (self.owner, *other_members):
            TripMembership.objects.create(trip=trip, user=user)
        return trip

    def test_select_season_and_keep_month_precision(self):
        earlier = self.make_ride()
        self.make_ride(ride_date='11.12.2026', hours='1:30')
        response = self.client.get(reverse('journal:list'), {'season': '2025/2026'})
        self.assertContains(response, 'Февраль 2026')
        self.assertNotContains(response, '11.12.2026')
        self.assertEqual(response.context['total_time'], '2 ч 30 мин')
        self.assertEqual((earlier.date, earlier.date_precision), (date(2026, 2, 1), Ride.DatePrecision.MONTH))
        summary = dashboard_summary(self.owner, year=2025)
        self.assertEqual((summary['minutes'], summary['season_minutes']), (240, 150))

    def test_outside_trip_peer_opts_in_once_and_edits_own_time(self):
        connect_friends(self.owner, self.friend)
        ride = self.make_ride(mentioned_friends=[self.friend.pk])
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(ride.get_absolute_url()).status_code, 404)
        self.client.force_login(self.friend)
        self.assertContains(self.client.get(reverse('journal:list')), 'Я тоже катался')
        self.assertEqual(dashboard_summary(self.friend)['count'], 0)
        join_url = reverse('journal:join', args=[ride.pk])
        self.assertContains(self.client.get(join_url), 'Ваше время на склоне')
        self.client.post(join_url, {'hours': '3'})
        self.client.post(join_url, {'hours': '10'})
        self.assertEqual(dashboard_summary(self.friend)['minutes'], 180)
        self.assertEqual(self.client.get(reverse('journal:edit', args=[ride.pk])).status_code, 404)
        self.client.post(reverse('journal:personal', args=[ride.pk]), {'hours': '3:15'})
        self.assertEqual(ride.participations.get(user=self.friend).minutes, 195)
        self.assertEqual(ride.participations.get(user=self.owner).minutes, 150)
        self.assertEqual(ride.participations.count(), 2)

    def test_private_trip_witness_can_join_and_ride_keeps_original_trip(self):
        source = self.create_trip('Первая поездка', self.friend)
        target = self.create_trip('Новая поездка', self.stranger)
        ride = self.make_ride(trip=source.pk, mentioned_friends=[self.friend.pk])
        row = visible_trip_rides(source, self.friend).get(pk=ride.pk)
        self.assertTrue(row.can_join)
        self.assertIsNone(row.personal_minutes)
        self.assertFalse(visible_trip_rides(source, self.stranger).exists())
        self.client.force_login(self.friend)
        self.client.post(reverse('journal:join', args=[ride.pk]), {'hours': '3'})
        self.assertEqual(visible_trip_rides(source, self.friend).get().personal_minutes, 180)
        self.client.force_login(self.owner)
        response = self.client.post(reverse('journal:edit', args=[ride.pk]), {
            'trip': target.pk, 'place': 'Другой склон', 'ride_date': '02.2026', 'hours': '1',
        })
        self.assertContains(response, 'Поездка закрепляется при создании катания.')
        ride.refresh_from_db()
        self.assertEqual(ride.trip, source)
        self.assertFalse(target.rides.exists())
        self.assertEqual(ride.participations.get(user=self.friend).minutes, 180)

    def test_gear_snapshot_survives_settings_changes_and_private_selection(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('journal:gear_new'), {
            'name': 'Трасса', 'board': 'Своя доска', 'stance_direction': 'regular', 'stance_width': '54',
            'front_angle': '15', 'rear_angle': '0', 'front_highback': '2 деления',
        })
        self.assertEqual(response.status_code, 302)
        setup = GearSetup.objects.get(owner=self.owner)
        ride = self.make_ride(gear_setup=setup.pk)
        self.client.post(reverse('journal:gear_edit', args=[setup.pk]), {
            'name': setup.name, 'board': setup.board, 'stance_width': '55', 'front_angle': '24',
        })
        self.client.post(reverse('journal:edit', args=[ride.pk]), {
            'place': ride.place, 'ride_date': '02.2026', 'hours': '3', 'gear_setup': setup.pk,
        })
        snapshot = ride.participations.get().gear_snapshot
        self.assertEqual((snapshot['front_angle'], snapshot['rear_angle'], snapshot['stance_width']), (15, 0, '54.0'))
        self.assertEqual(GearRevision.objects.filter(setup=setup).count(), 2)
        self.assertContains(self.client.get(ride.get_absolute_url()), '0°')
        self.client.force_login(self.friend)
        self.assertEqual(self.client.get(setup.get_absolute_url()).status_code, 404)
        result = self.client.post(reverse('journal:new'), {
            'place': ride.place, 'ride_date': '02.2026', 'hours': '3', 'gear_setup': setup.pk,
        })
        self.assertEqual(result.status_code, 200)
        self.assertFalse(Participation.objects.filter(user=self.friend).exists())

    def test_legacy_import_preserves_unknown_lines_and_is_idempotent(self):
        payload = {
            'fallback_place': 'Домашний склон',
            'text': '\n'.join([
                '2024–2025', 'Февраль', '2 Миша', '12.02 Восточный склон 1 час 30 минут',
                'Западный склон 1,5 часа', '-12 часов', 'Снаряжение:', 'Изменить ширину стойки',
                'Октябрь 2026', '15.12 2 часа Нина',
            ]),
        }
        self.client.force_login(self.owner)
        url = reverse('journal:import')
        response = self.client.post(url, {'action': 'preview', **payload})
        self.assertContains(response, 'Предпросмотр')
        self.assertEqual(Ride.objects.count(), 0)
        for _ in range(2):
            self.assertRedirects(self.client.post(url, {'action': 'import', **payload}), reverse('journal:list'))
        self.assertEqual(Ride.objects.count(), 3)
        self.assertEqual(sum(Participation.objects.values_list('minutes', flat=True)), 300)
        self.assertEqual(Ride.objects.get(place='Восточный склон').date, date(2025, 2, 12))
        note = ImportedNote.objects.get(owner=self.owner)
        self.assertIn('15.12 2 часа Нина', note.text)
        self.assertIn('-12 часов', note.text)
        self.assertIn('Изменить ширину стойки', note.text)
        self.client.force_login(self.friend)
        self.assertNotContains(self.client.get(reverse('journal:list')), note.text.splitlines()[-1])
