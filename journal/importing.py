import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction

from .forms import RideDateField, RideHoursField
from .models import GearRevision, GearSetup, ImportedNote, MONTHS, Participation, Ride


@dataclass(frozen=True)
class RideRow:
    line: int
    date: date
    precision: str
    minutes: int
    place: str
    companions: str
    coach: str
    notes: str
    gear: str


@dataclass(frozen=True)
class GearRow:
    line: int
    name: str
    board: str
    bindings: str
    boots: str


SEASON_HEADER = re.compile(r'^(?:сезон\s+)?(20\d{2})\s*[-–—/]\s*((?:20)?\d{2})(?=\s|$|:)(.*)$', re.I)
MONTH_HEADER = re.compile(r'^(' + '|'.join(MONTHS) + r')(?:\s+(20\d{2}))?(?=\s|$|:)(.*)$', re.I)
SHORT_DATE = re.compile(r'^(\d{1,2})\.(\d{2})(?:\.(20\d{2}))?\s+(.+)$')
HOURS_NUMBER = r'(?P<hours>\d{1,2}(?::[0-5]\d|[.,]\d{1,4})?)'
HOURS_UNIT = r'(?:час(?:а|ов)?|ч\.?|h)'
HOURS_TAIL = r'(?:\s+(?P<minutes>[0-5]?\d)\s*(?:мин(?:ут(?:ы)?)?|m)\.?)?'
DURATION_START = re.compile(HOURS_NUMBER + rf'(?:\s*{HOURS_UNIT}{HOURS_TAIL})?(?=\s|$|[-–—,;])', re.I)
DURATION_WITH_UNIT = re.compile(r'(?<![\w.,])' + HOURS_NUMBER + rf'\s*{HOURS_UNIT}{HOURS_TAIL}(?=\s|$|[-–—,;])', re.I)
SUMMARY_LINE = re.compile(r'^[-–—]\d+(?:[,.]\d+)?\s*(?:час\w*|ч\.?)\s*$|\b(?:итого|всего|за сезон)\b', re.I)
GEAR_LINE = re.compile(r'^(?:(?:новый|старый|будущий)\s+сетап|снаряжение|сетап|настройки|крепления|ботинки|ширина стойки|углы|хайбэки|доска|план|попробовать|на следующий сезон)\b', re.I)


def year_for_month(month, season):
    return season if month >= 10 else season + 1


class LegacyNotes:
    def __init__(self, fallback_place):
        self.fallback_place = fallback_place or 'Место не указано'
        self.season = None
        self.month = None
        self.in_gear = False
        self.notes = []
        self.hours_field = RideHoursField(max_length=16)

    def read(self, number, line):
        if match := SEASON_HEADER.fullmatch(line):
            start = int(match[1])
            end = int(match[2]) if len(match[2]) == 4 else 2000 + int(match[2])
            if end == start + 1:
                self.season, self.month, self.in_gear = start, None, False
                if match[3].strip(' :-–—'):
                    self.notes.append(line)
                return None
        if match := MONTH_HEADER.fullmatch(line):
            month = next(i for i, name in enumerate(MONTHS, start=1) if name.casefold() == match[1].casefold())
            year = int(match[2]) if match[2] else year_for_month(month, self.season) if self.season else None
            if match[2] and self.season and year != year_for_month(month, self.season):
                self.season = None
            self.month, self.in_gear = (date(year, month, 1) if year else None), False
            if year is None or match[3].strip(' :-–—'):
                self.notes.append(line)
            return None
        if SUMMARY_LINE.search(line):
            self.notes.append(line)
            return None
        if GEAR_LINE.match(line):
            if line.endswith(':') or len(line.split()) <= 2:
                self.in_gear = True
            self.notes.append(line)
            return None
        if self.in_gear:
            self.notes.append(line)
            return None

        line_body = re.sub(r'^[-–—•]\s+', '', line)
        day, precision = self.month, Ride.DatePrecision.MONTH
        match = SHORT_DATE.fullmatch(line_body)
        if match and (match[3] or DURATION_WITH_UNIT.search(match[4]) or DURATION_START.match(match[4])):
            month = int(match[2])
            year = int(match[3]) if match[3] else year_for_month(month, self.season) if self.season else None
            if year is None and self.month and self.month.month == month:
                year = self.month.year
            try:
                day = date(year, month, int(match[1])) if year else None
            except ValueError:
                day = None
            precision, line_body = Ride.DatePrecision.DAY, match[4]
        match = DURATION_WITH_UNIT.search(line_body) or DURATION_START.match(line_body)
        if day is not None and match:
            try:
                duration = self.hours_field.clean(match['hours']) + int(match['minutes'] or 0)
            except ValidationError:
                duration = 0
            place = line_body[:match.start()].strip(' \t-–—,:;') or self.fallback_place
            rest = line_body[match.end():].strip(' \t-–—,:;')
            companions, coach, notes = '', '', ''
            if re.search(r'\b(?:инструктор|тренер)\w*\b', rest, re.I) and len(rest) <= 150:
                coach = rest
            elif len(rest) <= 100 and not re.search(r'[.!?()]', rest):
                companions = rest
            else:
                notes = rest[:5000]
            if 1 <= duration <= 1440 and len(place) <= 160 and len(rest) <= 5000:
                return RideRow(number, day, precision, duration, place, companions, coach, notes, '')
        self.notes.append(line)
        return None


def parse_notes(text, user, fallback_place=''):
    rides, setups, errors = [], [], []
    legacy = LegacyNotes(fallback_place)
    known_setups = set(GearSetup.objects.filter(owner=user).values_list('name', flat=True))
    date_field = RideDateField(max_length=10)
    hours_field = RideHoursField(max_length=16)
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if '|' not in line:
            if ride := legacy.read(number, line.strip()):
                rides.append(ride)
            continue
        columns = [column.strip() for column in line.split('|')]
        if columns[0].lower() == 'сетап':
            if not 3 <= len(columns) <= 5 or not columns[1] or not columns[2]:
                errors.append(f'Строка {number}. Укажите название сетапа и доску.')
                continue
            columns += [''] * (5 - len(columns))
            if any(len(value) > limit for value, limit in zip(columns[1:], (100, 150, 150, 150))):
                errors.append(f'Строка {number}. Сократите название снаряжения.')
                continue
            setups.append(GearRow(number, *columns[1:]))
            known_setups.add(columns[1])
            continue
        if not 3 <= len(columns) <= 7 or not columns[2]:
            errors.append(f'Строка {number}. Укажите дату, часы и место через вертикальную черту.')
            continue
        columns += [''] * (7 - len(columns))
        if any(len(value) > limit for value, limit in zip(columns[2:], (160, 300, 150, 5000, 100))):
            errors.append(f'Строка {number}. Сократите одно из полей.')
            continue
        try:
            day, precision = date_field.clean(columns[0])
            minutes = hours_field.clean(columns[1])
        except ValidationError as error:
            errors.append(f'Строка {number}. {error.messages[0]}')
            continue
        rides.append(RideRow(number, day, precision, minutes, *columns[2:]))
    errors.extend(
        f'Строка {row.line}. Укажите существующий сетап или добавьте строку с его настройками.'
        for row in rides if row.gear and row.gear not in known_setups
    )
    if not rides and not setups and not legacy.notes and not errors:
        errors.append('Добавьте хотя бы одну строку заметок.')
    return rides, setups, legacy.notes, errors


@transaction.atomic
def import_notes(user, rides, setups, notes):
    setups_created = 0
    rides_created = 0
    for row in setups:
        setup, created = GearSetup.objects.get_or_create(
            owner=user, name=row.name,
            defaults={'board': row.board, 'bindings': row.bindings, 'boots': row.boots},
        )
        if (setup.board, setup.bindings, setup.boots) != (row.board, row.bindings, row.boots):
            raise ValidationError(f'Строка {row.line}. Сетап с таким названием уже есть с другими настройками.')
        if created:
            GearRevision.objects.create(setup=setup, snapshot=setup.snapshot())
            setups_created += 1
    names = {row.gear for row in rides if row.gear}
    gear_by_name = {setup.name: setup for setup in GearSetup.objects.filter(owner=user, name__in=names)}
    occurrences = Counter()
    for row in rides:
        descriptor = (row.date.isoformat(), row.precision, row.minutes, row.place, row.companions, row.coach, row.notes, row.gear)
        occurrences[descriptor] += 1
        import_key = hashlib.sha256(json.dumps((descriptor, occurrences[descriptor]), ensure_ascii=False).encode()).hexdigest()
        ride, created = Ride.objects.get_or_create(
            owner=user, import_key=import_key,
            defaults={
                'date': row.date, 'date_precision': row.precision, 'place': row.place,
                'companions': row.companions, 'coach': row.coach, 'notes': row.notes,
            },
        )
        if created:
            setup = gear_by_name.get(row.gear)
            Participation.objects.create(
                ride=ride, user=user, minutes=row.minutes, gear_setup=setup,
                gear_snapshot=setup.snapshot() if setup else {},
            )
            rides_created += 1
    if notes:
        content = '\n'.join(notes)
        digest = hashlib.sha256(content.encode()).hexdigest()
        ImportedNote.objects.get_or_create(owner=user, digest=digest, defaults={'text': content})
    return rides_created, setups_created
