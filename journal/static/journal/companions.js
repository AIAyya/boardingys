(() => {
  const form = document.querySelector('[data-ride-form]');
  if (!form) return;

  const trip = form.querySelector('select[name="trip"]');
  const options = Array.from(form.querySelectorAll('[data-companion]'));
  const empty = form.querySelector('[data-no-companions]');
  if (!empty) return;

  function updateOptions() {
    let visible = 0;
    const tripId = trip ? trip.value : form.dataset.fixedTrip;
    for (const option of options) {
      const available = tripId
        ? option.dataset.trips.split(',').includes(tripId)
        : option.dataset.companion === 'friend';
      option.closest('label').hidden = !available;
      option.disabled = !available;
      if (available) visible += 1;
    }
    empty.hidden = visible > 0;
  }

  if (trip) trip.addEventListener('change', updateOptions);
  updateOptions();
})();
