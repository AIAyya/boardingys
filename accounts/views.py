from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from progression.services import mark_preowned_skills

from .forms import OnboardingForm, ProfileForm, RegistrationForm
from .models import Rider
from .navigation import auth_destination, safe_next


def _next_from_form(request):
    return safe_next(request.POST.get("next", request.GET.get("next")))


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def sign_in(request):
    target = _next_from_form(request)
    if request.user.is_authenticated:
        return redirect(auth_destination(request.user, target))
    form = AuthenticationForm(request, data=request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        login(request, user)
        return redirect(auth_destination(user, target))
    return render(request, "accounts/login.html", {"form": form, "next": target})


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def register(request):
    target = _next_from_form(request)
    if request.user.is_authenticated:
        return redirect(auth_destination(request.user, target))
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                user = form.save()
        except IntegrityError:
            if not get_user_model().objects.filter(username=form.cleaned_data["username"]).exists():
                raise
            form.add_error("username", "Этот логин уже используется.")
        else:
            login(request, user)
            return redirect(auth_destination(user, target))
    return render(request, "accounts/register.html", {"form": form, "next": target})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def onboarding(request):
    target = _next_from_form(request)
    rider, _ = Rider.objects.get_or_create(user=request.user)
    if rider.onboarded:
        return redirect(target or "dashboard")
    form = OnboardingForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            updated = Rider.objects.filter(pk=rider.pk, onboarded=False).update(
                level=form.estimated_level(), assessment=form.assessment(), onboarded=True,
            )
            if updated:
                mark_preowned_skills(request.user, form.cleaned_data["skills"])
        if updated and request.POST.get("via_chat") == "1" and target in ("", reverse("dashboard")):
            request.session["offer_buddy_tour"] = True
        return redirect(target or "dashboard")
    return render(request, "accounts/onboarding.html", {"form": form, "next": target})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def profile(request):
    rider, _ = Rider.objects.get_or_create(user=request.user)
    form = ProfileForm(request.POST if request.method == "POST" else None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Имя сохранено.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form, "rider": rider})


@never_cache
@login_required
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def change_password(request):
    form = PasswordChangeForm(request.user, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "Пароль изменён.")
        return redirect("accounts:profile")
    return render(request, "accounts/change_password.html", {"form": form})


@never_cache
@require_POST
def sign_out(request):
    logout(request)
    return redirect("accounts:login")
