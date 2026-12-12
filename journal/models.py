from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse


MONTHS = (
    'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
    'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь',
)


class GearSetup(models.Model):
    class Direction(models.TextChoices):
        REGULAR = 'regular', 'Regular · левая вперёд'
        GOOFY = 'goofy', 'Goofy · правая вперёд'

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='gear_setups')
    name = models.CharField('Название сетапа', max_length=100)
    board = models.CharField('Доска', max_length=150)
    bindings = models.CharField('Крепления', max_length=150, blank=True)
    boots = models.CharField('Ботинки', max_length=150, blank=True)
    stance_width = models.DecimalField(
        'Ширина стойки, см', max_digits=4, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(150)],
    )
    front_angle = models.SmallIntegerField(
        'Угол переднего крепления, °', null=True, blank=True,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
    )
    rear_angle = models.SmallIntegerField(
        'Угол заднего крепления, °', null=True, blank=True,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
    )
    stance_direction = models.CharField('Направление стойки', max_length=7, blank=True, choices=Direction.choices)
    front_highback = models.CharField('Наклон переднего хайбэка', max_length=100, blank=True)
    rear_highback = models.CharField('Наклон заднего хайбэка', max_length=100, blank=True)
    setback = models.CharField('Смещение стойки', max_length=100, blank=True)
    notes = models.TextField('Заметка о сетапе', max_length=3000, blank=True)
    archived = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    SNAPSHOT_FIELDS = (
        'name', 'board', 'bindings', 'boots', 'stance_direction', 'stance_width',
        'front_angle', 'rear_angle', 'front_highback', 'rear_highback', 'setback', 'notes',
    )

    class Meta:
        ordering = ('archived', 'name', 'pk')
        constraints = [models.UniqueConstraint(fields=('owner', 'name'), name='journal_unique_gear_setup_name')]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('journal:gear_detail', args=[self.pk])

    def snapshot(self):
        result = {field: getattr(self, field) for field in self.SNAPSHOT_FIELDS}
        result['stance_direction_label'] = self.get_stance_direction_display()
        if self.stance_width is not None:
            result['stance_width'] = f'{self.stance_width:.1f}'
        return result


class GearRevision(models.Model):
    setup = models.ForeignKey(GearSetup, on_delete=models.CASCADE, related_name='revisions')
    snapshot = models.JSONField(default=dict)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-recorded_at', '-pk')


class Ride(models.Model):
    class DatePrecision(models.TextChoices):
        DAY = 'day', 'Точный день'
        MONTH = 'month', 'Только месяц'

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='created_rides')
    trip = models.ForeignKey('trips.Trip', on_delete=models.SET_NULL, null=True, blank=True, related_name='rides')
    place = models.CharField('Курорт или склон', max_length=160)
    date = models.DateField('Дата')
    date_precision = models.CharField(max_length=5, choices=DatePrecision.choices, default=DatePrecision.DAY)
    coach = models.CharField('Тренер', max_length=150, blank=True)
    companions = models.CharField('Другие спутники', max_length=300, blank=True)
    notes = models.TextField('Заметка', max_length=5000, blank=True)
    import_key = models.CharField(max_length=64, null=True, blank=True, editable=False)
    mentioned_friends = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name='ride_mentions',
    )

    class Meta:
        ordering = ('-date', '-pk')
        constraints = [
            models.CheckConstraint(
                condition=models.Q(date_precision='day') | models.Q(date_precision='month', date__day=1),
                name='journal_ride_valid_date_precision',
            ),
            models.UniqueConstraint(fields=('owner', 'import_key'), name='journal_unique_ride_import_key'),
        ]

    def __str__(self):
        return f'{self.place}, {self.date_label}'

    def get_absolute_url(self):
        return reverse('journal:detail', args=[self.pk])

    @property
    def date_label(self):
        if self.date_precision == self.DatePrecision.MONTH:
            return f'{MONTHS[self.date.month - 1]} {self.date.year}'
        return self.date.strftime('%d.%m.%Y')

    @property
    def season(self):
        year = self.date.year if self.date.month >= 10 else self.date.year - 1
        return f'{year}/{year + 1}'


class Participation(models.Model):
    ride = models.ForeignKey(Ride, on_delete=models.CASCADE, related_name='participations')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='ride_participations')
    minutes = models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(1440)])
    gear_setup = models.ForeignKey(GearSetup, on_delete=models.SET_NULL, null=True, blank=True, related_name='usages')
    gear_snapshot = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('ride', 'user'), name='journal_one_participation_per_ride'),
            models.CheckConstraint(condition=models.Q(minutes__range=(1, 1440)), name='journal_valid_minutes'),
        ]

    @property
    def duration_label(self):
        from .services import duration_label

        return duration_label(self.minutes)


class ImportedNote(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='imported_journal_notes')
    digest = models.CharField(max_length=64)
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at', '-pk')
        constraints = [models.UniqueConstraint(fields=('owner', 'digest'), name='journal_unique_imported_note')]
