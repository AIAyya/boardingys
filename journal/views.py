from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from trips.services import can_access_trip, visible_trips

from .forms import GearSetupForm, ImportForm, ParticipationForm, RideForm
from .importing import import_notes, parse_notes
from .models import GearRevision, GearSetup, ImportedNote, Participation, Ride
from .services import duration_label, journal_entries, pending_rides, ride_companions, rider_name, season_range, season_year, visible_rides


READ_WRITE = ['GET', 'HEAD', 'POST']


@login_required
@require_safe
def ride_list(request):
    entries = journal_entries(request.user)
    current = season_year(timezone.localdate())
    years = {season_year(day) for day in entries.values_list('ride__date', flat=True)}
    options = {f'{year}/{year + 1}': year for year in sorted(years | {current}, reverse=True)}
    default_year = current if current in years or not years else max(years)
    selected = request.GET.get('season', f'{default_year}/{default_year + 1}')
    if selected in options:
        start, end = season_range(options[selected])
        entries = entries.filter(ride__date__gte=start, ride__date__lt=end)
    else:
        selected = 'all'
    totals = entries.aggregate(count=Count('pk'), minutes=Sum('minutes', default=0))
    page = Paginator(entries, 25).get_page(request.GET.get('page'))
    rows = [(entry, ride_companions(entry.ride, request.user)) for entry in page]
    return render(request, 'journal/list.html', {
        'rows': rows, 'page': page, 'selected': selected, 'seasons': options,
        'total_count': totals['count'], 'total_time': duration_label(totals['minutes']),
        'invitations': pending_rides(request.user),
        'imported_notes': ImportedNote.objects.filter(owner=request.user),
    })


@login_required
@require_safe
def ride_detail(request, pk):
    ride = get_object_or_404(visible_rides(request.user).select_related('owner', 'trip'), pk=pk)
    participation = ride.participations.filter(user=request.user).first()
    joined = {item.user_id: rider_name(item.user) for item in ride.participations.select_related('user')}
    mentioned = {friend.pk: rider_name(friend) for friend in ride.mentioned_friends.all()}
    companions = [(name, person_id in joined) for person_id, name in (mentioned | joined).items() if person_id != request.user.pk]
    trip = ride.trip if ride.trip_id and can_access_trip(request.user, ride.trip) else None
    from progression.catalog import SKILLS_BY_SLUG

    my_skills = [
        SKILLS_BY_SLUG[slug]
        for slug in ride.rider_skills.filter(user=request.user, status='mastered').values_list('slug', flat=True)
        if slug in SKILLS_BY_SLUG
    ] if participation else []
    return render(request, 'journal/detail.html', {
        'ride': ride, 'participation': participation, 'trip': trip, 'companions': companions, 'my_skills': my_skills,
        'can_join': not participation and pending_rides(request.user).filter(pk=pk).exists(),
        'is_owner': request.user.pk == ride.owner_id,
    })


@login_required
@require_http_methods(READ_WRITE)
def ride_edit(request, pk=None):
    user = request.user
    ride = get_object_or_404(Ride, pk=pk, owner=user) if pk else None
    personal = Participation.objects.filter(ride=ride, user=user).first() if ride else None
    initial = {}
    if not ride and request.method != 'POST' and (trip_pk := request.GET.get('trip')):
        try:
            trip_pk = int(trip_pk)
        except ValueError:
            raise Http404 from None
        if not 0 < trip_pk <= 2**63 - 1:
            raise Http404
        trip = get_object_or_404(visible_trips(user), pk=trip_pk)
        initial = {'trip': trip, 'place': trip.resort}
    data = request.POST if request.method == 'POST' else None
    ride_form = RideForm(data, user=user, instance=ride, initial=initial)
    participation_form = ParticipationForm(data, user=user, instance=personal)
    if request.method == 'POST':
        ride_valid = ride_form.is_valid()
        participation_valid = participation_form.is_valid()
        if ride_valid and participation_valid:
            with transaction.atomic():
                saved_ride = ride_form.save()
                participation_form.save(ride=saved_ride)
            messages.success(request, 'Катание сохранено.' if ride else 'Катание добавлено в дневник.')
            return redirect(saved_ride)
    return render(request, 'journal/ride_form.html', {
        'ride': ride, 'form': ride_form, 'personal': participation_form,
        'heading': 'Редактировать катание' if ride else 'Записать катание',
    })


@login_required
@require_http_methods(READ_WRITE)
def ride_join(request, pk):
    user = request.user
    ride = get_object_or_404(visible_rides(user).select_related('owner'), pk=pk)
    if ride.participations.filter(user=user).exists():
        return redirect(ride)
    if not pending_rides(user).filter(pk=pk).exists():
        raise Http404
    form = ParticipationForm(request.POST if request.method == 'POST' else None, user=user)
    if request.method == 'POST' and form.is_valid():
        submitted = form.save(ride=ride, commit=False)
        with transaction.atomic():
            if not pending_rides(user).filter(pk=pk).exists() and not ride.participations.filter(user=user).exists():
                raise Http404
            _, created = Participation.objects.get_or_create(
                ride=ride, user=user,
                defaults={'minutes': submitted.minutes, 'gear_setup': submitted.gear_setup, 'gear_snapshot': submitted.gear_snapshot},
            )
        if created:
            messages.success(request, 'Катание добавлено в ваш дневник.')
        return redirect(ride)
    return render(request, 'journal/personal_form.html', {
        'ride': ride, 'form': form, 'heading': 'Я тоже катался', 'button': 'Добавить в дневник',
        'summary': f'{ride.place} · {ride.date_label} · {rider_name(ride.owner)}',
    })


@login_required
@require_http_methods(READ_WRITE)
def participation_edit(request, pk):
    participation = get_object_or_404(Participation.objects.select_related('ride'), ride_id=pk, user=request.user)
    ride = participation.ride
    form = ParticipationForm(request.POST if request.method == 'POST' else None, user=request.user, instance=participation)
    if request.method == 'POST' and form.is_valid():
        form.save(ride=ride)
        messages.success(request, 'Ваше время и сетап сохранены.')
        return redirect(ride)
    return render(request, 'journal/personal_form.html', {
        'ride': ride, 'form': form, 'heading': 'Моё катание', 'button': 'Сохранить',
        'summary': f'{ride.place} · {ride.date_label}',
    })


@login_required
@require_safe
def gear_list(request):
    setups = GearSetup.objects.filter(owner=request.user).annotate(ride_count=Count('usages'))
    active, archived = [], []
    for setup in setups:
        (archived if setup.archived else active).append(setup)
    return render(request, 'journal/gear.html', {'active': active, 'archived': archived})


@login_required
@require_safe
def gear_detail(request, pk):
    setup = get_object_or_404(GearSetup, pk=pk, owner=request.user)
    return render(request, 'journal/gear_detail.html', {
        'setup': setup, 'snapshot': setup.snapshot(), 'revisions': setup.revisions.all(),
        'usages': setup.usages.filter(user=request.user).select_related('ride').order_by('-ride__date', '-ride_id')[:10],
    })


@login_required
@require_http_methods(READ_WRITE)
def gear_edit(request, pk=None):
    setup = get_object_or_404(GearSetup, pk=pk, owner=request.user) if pk else None
    previous = setup.snapshot() if setup else None
    form = GearSetupForm(request.POST if request.method == 'POST' else None, user=request.user, instance=setup)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            saved_setup = form.save()
            snapshot = saved_setup.snapshot()
            if snapshot != previous:
                GearRevision.objects.create(setup=saved_setup, snapshot=snapshot)
        messages.success(request, 'Сетап сохранён.')
        return redirect(saved_setup)
    return render(request, 'journal/gear_form.html', {
        'setup': setup, 'form': form, 'heading': 'Настроить сетап' if setup else 'Новый сетап',
    })


@login_required
@require_POST
def gear_archive(request, pk):
    setup = get_object_or_404(GearSetup, pk=pk, owner=request.user)
    setup.archived = request.POST.get('archived') == '1'
    setup.save(update_fields=['archived'])
    messages.success(request, 'Сетап перенесён в архив.' if setup.archived else 'Сетап восстановлен.')
    return redirect(setup)


@login_required
@require_http_methods(READ_WRITE)
def ride_import(request):
    form = ImportForm(request.POST if request.method == 'POST' else None)
    rides, setups, notes = [], [], []
    if request.method == 'POST' and form.is_valid():
        rides, setups, notes, errors = parse_notes(form.cleaned_data['text'], request.user, form.cleaned_data['fallback_place'])
        for error in errors:
            form.add_error('text', error)
        if not errors and request.POST.get('action') == 'import':
            try:
                count, setup_count = import_notes(request.user, rides, setups, notes)
            except ValidationError as error:
                form.add_error('text', error)
            else:
                messages.success(request, f'Добавлено катаний: {count}. Добавлено сетапов: {setup_count}.')
                return redirect('journal:list')
    return render(request, 'journal/import.html', {
        'form': form, 'rides': rides, 'setups': setups, 'notes': notes,
        'preview': request.method == 'POST' and not form.errors,
    })
