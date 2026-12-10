from django.http import HttpResponse
from django.urls import include, path
from django.views.decorators.http import require_safe

from dashboard import dashboard


@require_safe
def health(request):
    return HttpResponse("ok\n", content_type="text/plain")


urlpatterns = [
    path("", dashboard, name="dashboard"),
    path("accounts/", include("accounts.urls")),
    path("journal/", include("journal.urls")),
    path("progress/", include("progression.urls")),
    path("trips/", include("trips.urls")),
    path("healthz/", health, name="health"),
]
