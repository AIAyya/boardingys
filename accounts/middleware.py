from django.shortcuts import redirect
from django.utils.cache import add_never_cache_headers

from .models import Rider
from .navigation import onboarding_destination, safe_next


class RiderOnboardingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        current = request.resolver_match
        if current.url_name != "dashboard" and current.namespace not in {"journal", "trips", "progression"}:
            return None
        if not request.user.is_authenticated:
            return None
        try:
            rider = request.user.rider
        except Rider.DoesNotExist:
            rider, _ = Rider.objects.get_or_create(user=request.user)
        if rider.onboarded:
            return None
        response = redirect(onboarding_destination(safe_next(request.get_full_path())))
        add_never_cache_headers(response)
        return response
