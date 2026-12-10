from django import template

from journal.services import duration_label

register = template.Library()
register.filter("ride_duration", duration_label)
