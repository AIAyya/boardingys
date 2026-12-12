from urllib.parse import urlencode

from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from .models import Rider


def safe_next(target):
    if not isinstance(target, str):
        return ""
    target = target.strip()
    if target.startswith("/") and url_has_allowed_host_and_scheme(target, allowed_hosts=set()):
        return target
    return ""


def onboarding_destination(target):
    onboarding_url = reverse("accounts:onboarding")
    return f"{onboarding_url}?{urlencode({'next': target})}" if target else onboarding_url


def auth_destination(user, target):
    rider, _ = Rider.objects.get_or_create(user=user)
    if rider.onboarded:
        return target or reverse("dashboard")
    return onboarding_destination(target)
