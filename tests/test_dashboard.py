from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from accounts.models import Rider
from journal.models import Participation, Ride


class OverviewTests(TestCase):
    def test_guest_sees_sample_not_other_riders(self):
        response = self.client.get('/')
        self.assertContains(response, 'Демо-профиль')
        self.assertEqual(response.context['ride_count'], 12)
        self.assertContains(response, 'Используем cookie')
        self.assertEqual(Ride.objects.count(), 0)

    def test_season_picker_scopes_totals_to_rider_and_season(self):
        rider = get_user_model().objects.create_user('winter')
        other = get_user_model().objects.create_user('summer')
        Rider.objects.update_or_create(user=rider, defaults={'onboarded': True})
        for owner, date_, minutes in ((rider, date(2026, 1, 1), 90),
                                      (rider, date(2026, 12, 1), 120),
                                      (other, date(2026, 1, 1), 300)):
            ride = Ride.objects.create(owner=owner, date=date_, place='Курорт')
            Participation.objects.create(user=owner, ride=ride, minutes=minutes)
        self.client.force_login(rider)
        response = self.client.get('/', {'season': '2025'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.context['ride_count'], response.context['hours']), (1, '1,5'))
        self.assertNotContains(response, 'Демо-профиль')
        self.assertEqual(next(row['hours'] for row in response.context['bars'] if row['label'] == 'Янв'), '1,5')
