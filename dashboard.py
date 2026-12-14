"""Season overview for signed-in riders and an anonymous sample profile."""
from datetime import date
from math import ceil

from django.db.models import Count, Sum
from django.db.models.functions import ExtractMonth
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from journal.services import dashboard_summary, journal_entries, season_range, season_year
from progression.services import dashboard_progress

MONTH_NAMES = ('Янв', 'Фев', 'Мар', 'Апр', 'Май', 'Июн', 'Июл', 'Авг', 'Сен', 'Окт', 'Ноя', 'Дек')
# Fictional public profile. Sample rides are never written to a user's journal.
SAMPLE_RIDES = (
    (date(2025, 11, 23), 'Игора', 150),
    (date(2025, 12, 6), 'Игора', 240),
    (date(2025, 12, 20), 'Красное Озеро', 270),
    (date(2026, 1, 4), 'Шерегеш', 210),
    (date(2026, 1, 5), 'Шерегеш', 300),
    (date(2026, 1, 6), 'Шерегеш', 240),
    (date(2026, 2, 7), 'Игора', 225),
    (date(2026, 2, 21), 'Красное Озеро', 270),
    (date(2026, 2, 22), 'Красное Озеро', 180),
    (date(2026, 2, 28), 'Игора', 195),
    (date(2026, 3, 7), 'Архыз', 240),
    (date(2026, 3, 8), 'Архыз', 210),
)


def number(value):
    return f'{value:.1f}'.rstrip('0').rstrip('.').replace('.', ',')


def chart_data(months):
    hours_max = max(4, max((row[0] / 60 for row in months.values()), default=0))
    hours_max = ceil(hours_max / 4) * 4
    rides_max = max(4, max((row[1] for row in months.values()), default=0))
    rides_max = ((rides_max + 3) // 4) * 4
    bars = []
    for m in (10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9):
        minutes, count = months.get(m, (0, 0))
        bars.append(dict(label=MONTH_NAMES[m - 1], hours=number(minutes / 60), count=count,
                         hour_height=round(minutes / 60 * 100 / hours_max),
                         count_height=round(count * 100 / rides_max)))
    return bars, [(number(hours_max * i / 4), rides_max * i // 4) for i in range(4, -1, -1)]


@never_cache
def dashboard(request):
    current = season_year(timezone.localdate())
    default = current if request.user.is_authenticated else 2025
    if request.user.is_authenticated:
        records = journal_entries(request.user)
        years = {season_year(d) for d in records.values_list('ride__date', flat=True)} | {default}
    else:
        years = {2025, current}
    try:
        selected = int(request.GET.get('season', default))
    except ValueError:
        selected = default
    if selected not in years:
        selected = default
    start, end = season_range(selected)
    if request.user.is_authenticated:
        summary = dashboard_summary(request.user, year=selected)
        progress = dashboard_progress(request.user)
        rows = records.filter(ride__date__gte=start, ride__date__lt=end).order_by().annotate(
            month=ExtractMonth('ride__date')).values('month').annotate(minutes=Sum('minutes'), cnt=Count('pk'))
        months = {row['month']: (row['minutes'], row['cnt']) for row in rows}
        latest = summary['latest'][:3]
    else:
        samples = [ride for ride in SAMPLE_RIDES if start <= ride[0] < end]
        summary = {'season_minutes': sum(r[2] for r in samples), 'season_count': len(samples)}
        progress = dict(level=3, level_name='Уверенный райдер', percent=64, mastered_count=8,
                        next_skill='Связанные резаные повороты')
        months = {}
        for day, _, minutes in samples:
            total, count = months.get(day.month, (0, 0))
            months[day.month] = total + minutes, count + 1
        latest = [dict(place=place, label=day.strftime('%d.%m.%Y'), minutes=minutes)
                  for day, place, minutes in reversed(samples[-3:])]
    for row in latest:
        row['hours'] = number(row['minutes'] / 60)
    bars, ticks = chart_data(months)
    return render(request, 'dashboard.html', {
        'offer_buddy_tour': (
            request.user.is_authenticated and request.method == 'GET'
            and request.session.pop('offer_buddy_tour', False)
        ),
        'seasons': [(y, f'{y}/{str(y+1)[-2:]}') for y in sorted(years, reverse=True)],
        'selected': selected, 'journal_season': f'{selected}/{selected + 1}',
        'hours': number(summary['season_minutes'] / 60), 'ride_count': summary['season_count'],
        'progress': progress, 'bars': bars, 'ticks': ticks, 'latest': latest,
    })
