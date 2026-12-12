from django.urls import path

from . import passkeys, views


app_name = "accounts"
urlpatterns = [
    path("login/", views.sign_in, name="login"),
    path("register/", views.register, name="register"),
    path("onboarding/", views.onboarding, name="onboarding"),
    path("profile/", views.profile, name="profile"),
    path("password/", views.change_password, name="password"),
    path("logout/", views.sign_out, name="logout"),
    path("passkeys/register/options/", passkeys.registration_options, name="passkey_registration_options"),
    path("passkeys/register/verify/", passkeys.registration_verify, name="passkey_registration_verify"),
    path("passkeys/login/options/", passkeys.login_options, name="passkey_login_options"),
    path("passkeys/login/verify/", passkeys.login_verify, name="passkey_login_verify"),
    path("passkeys/<int:pk>/delete/", passkeys.remove, name="passkey_remove"),
]
