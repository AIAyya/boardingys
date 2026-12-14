import hashlib
import json
from datetime import timedelta
from urllib.parse import urlencode

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from webauthn.helpers import bytes_to_base64url

from progression.models import RiderSkill

from .models import Passkey, PasskeyChallenge


PASSWORD = "Cedar-ridge-lift-41!"


class AccountTests(TestCase):
    @override_settings(ALLOWED_HOSTS=["192.0.2.1"], CSRF_TRUSTED_ORIGINS=["https://192.0.2.1:8443"])
    def test_login_checks_origin_port_and_leaves_other_apps_cookies_alone(self):
        user = get_user_model().objects.create_user("anna", password=PASSWORD)
        client = Client(enforce_csrf_checks=True, HTTP_HOST="192.0.2.1:8443")
        # In shared-host mode our neighbour can own the default Django names.
        ours, theirs = ("boardlog_", "") if settings.BOARDLOG_SHARED_HOST else ("", "other_")
        client.cookies[theirs + "sessionid"] = "other-session"
        client.cookies[theirs + "csrftoken"] = "a" * 32
        url = reverse("accounts:login")
        page = client.get(url, secure=True)
        data = {
            "username": user.username, "password": PASSWORD,
            "csrfmiddlewaretoken": page.cookies[ours + "csrftoken"].value,
        }
        rejected = client.post(url, data, secure=True, HTTP_ORIGIN="https://192.0.2.1")
        self.assertEqual(rejected.status_code, 403)
        origin = "https://192.0.2.1:8443"
        wrong_token = {**data, "csrfmiddlewaretoken": client.cookies[theirs + "csrftoken"].value}
        self.assertEqual(client.post(url, wrong_token, secure=True, HTTP_ORIGIN=origin).status_code, 403)
        signed_in = client.post(url, data, secure=True, HTTP_ORIGIN=origin)
        self.assertRedirects(signed_in, reverse("accounts:onboarding"), fetch_redirect_response=False)
        self.assertIn(ours + "sessionid", signed_in.cookies)
        self.assertEqual(client.session["_auth_user_id"], str(user.pk))
        self.assertEqual(client.cookies[theirs + "sessionid"].value, "other-session")
        self.assertEqual(client.cookies[theirs + "csrftoken"].value, "a" * 32)

    def test_registration_assessment_and_return_to_invitation(self):
        target = "/trips/invite/example/?from=friend"
        start = self.client.post(reverse("accounts:register"), {
            "first_name": "Анна", "username": "anna", "password1": PASSWORD,
            "password2": PASSWORD, "next": target,
        })
        onboarding = reverse("accounts:onboarding")
        self.assertRedirects(start, f"{onboarding}?{urlencode({'next': target})}", fetch_redirect_response=False)
        self.assertEqual(int(start.cookies[settings.SESSION_COOKIE_NAME]["max-age"]), settings.SESSION_COOKIE_AGE)
        self.assertTrue(start.cookies[settings.SESSION_COOKIE_NAME]["httponly"])

        finish = self.client.post(onboarding, {
            "experience": "4", "technique": "3", "terrain": "3", "skills": ["edge-stop"], "next": target,
        })
        self.assertRedirects(finish, target, fetch_redirect_response=False)
        user = get_user_model().objects.get(username="anna")
        self.assertEqual(user.get_short_name(), "Анна")
        self.assertEqual(user.rider.level, 3)
        self.assertEqual(user.rider.assessment, {"experience": 4, "technique": 3, "terrain": 3})
        self.assertTrue(user.rider.onboarded)
        skill = RiderSkill.objects.get(user=user, slug="edge-stop")
        self.assertEqual(skill.status, RiderSkill.Status.MASTERED)
        self.assertIsNone(skill.mastered_at)

        # A returning rider goes directly to the intended destination.
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.client.post(reverse("accounts:logout"))
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 302)
        signin = self.client.post(reverse("accounts:login"), {"username": "anna", "password": PASSWORD, "next": target})
        self.assertRedirects(signin, target, fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("accounts:profile")), "Анна")

    def test_login_rejects_external_redirects_and_wrong_password(self):
        user = get_user_model().objects.create_user("anna", password=PASSWORD)
        user.rider.onboarded = True
        user.rider.save(update_fields=["onboarded"])
        url = reverse("accounts:login")
        response = self.client.post(url, {"username": "anna", "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        response = self.client.post(url, {"username": "anna", "password": PASSWORD, "next": "//example.org/foo"})
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)

    def test_profile_changes_password_without_logging_out(self):
        user = get_user_model().objects.create_user("anna", password=PASSWORD)
        self.client.force_login(user)
        self.assertRedirects(self.client.post(reverse("accounts:profile"), {"first_name": "Анна"}), reverse("accounts:profile"))
        password = "New-boarding-better-95!"
        response = self.client.post(reverse("accounts:password"), {
            "old_password": PASSWORD, "new_password1": password, "new_password2": password,
        })
        self.assertRedirects(response, reverse("accounts:profile"))
        user.refresh_from_db()
        self.assertEqual(user.first_name, "Анна")
        self.assertTrue(user.check_password(password))
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))

    def test_incomplete_rider_is_redirected_from_app_pages(self):
        user = get_user_model().objects.create_user("anna", password=PASSWORD)
        self.client.force_login(user)
        onboarding = reverse("accounts:onboarding")
        for path in ("/", "/journal/", "/progress/", "/trips/", "/trips/invite/example/?from=friend"):
            with self.subTest(path=path):
                expected = f"{onboarding}?{urlencode({'next': path})}"
                self.assertRedirects(self.client.get(path), expected)


class OnboardingTests(TestCase):
    answers = {"experience": "3", "technique": "2", "terrain": "2", "skills": ["edge-stop"]}

    def setUp(self):
        self.onboarding = reverse("accounts:onboarding")
        self.dashboard = reverse("dashboard")

    def test_chat_and_form_save_the_same_answers_and_only_chat_offers_a_tour(self):
        for mode, extra in (("chat", {"via_chat": "1"}), ("form", {})):
            with self.subTest(mode=mode):
                user = get_user_model().objects.create_user(mode)
                self.client.force_login(user)
                response = self.client.post(self.onboarding, {**self.answers, **extra}, follow=True)
                self.assertRedirects(response, self.dashboard)
                self.assertIs(response.context["offer_buddy_tour"], mode == "chat")
                self.assertFalse(self.client.get(self.dashboard).context["offer_buddy_tour"])
                user.rider.refresh_from_db()
                self.assertTrue(user.rider.onboarded)
                self.assertEqual(user.rider.assessment, {"experience": 3, "technique": 2, "terrain": 2})
                self.assertEqual(user.rider.level, 2)
                skill = RiderSkill.objects.get(user=user)
                self.assertEqual(skill.slug, "edge-stop")
                self.assertEqual(skill.status, RiderSkill.Status.MASTERED)

    def test_resubmission_and_returning_login_do_not_restart_onboarding(self):
        user = get_user_model().objects.create_user("anna", password=PASSWORD)
        self.client.force_login(user)
        data = {**self.answers, "via_chat": "1", "next": self.dashboard}
        first = self.client.post(self.onboarding, data, follow=True)
        self.assertTrue(first.context["offer_buddy_tour"])
        repeated = self.client.post(self.onboarding, {
            **data, "technique": "5", "skills": ["edge-stop", "ollie"],
        }, follow=True)
        self.assertRedirects(repeated, self.dashboard)
        self.assertFalse(repeated.context["offer_buddy_tour"])
        user.rider.refresh_from_db()
        self.assertEqual(user.rider.assessment["technique"], 2)
        self.assertEqual(user.rider.level, 2)
        self.assertEqual(RiderSkill.objects.get(user=user).slug, "edge-stop")

        self.client.post(reverse("accounts:logout"))
        signed_in = self.client.post(reverse("accounts:login"), {
            "username": user.username, "password": PASSWORD,
        }, follow=True)
        self.assertRedirects(signed_in, self.dashboard)
        self.assertFalse(signed_in.context["offer_buddy_tour"])

    def test_invalid_chat_preserves_other_answers_and_next_without_saving(self):
        user = get_user_model().objects.create_user("anna")
        self.client.force_login(user)
        target = "/trips/invite/example/?from=friend"
        for invalid, destination in (("6", self.dashboard), ("", target)):
            with self.subTest(technique=invalid):
                response = self.client.post(self.onboarding, {
                    **self.answers, "technique": invalid, "via_chat": "1", "next": destination,
                })
                self.assertEqual(response.status_code, 200)
                form = response.context["form"]
                self.assertIn("technique", form.errors)
                for key in ("experience", "terrain", "skills"):
                    self.assertEqual(form[key].value(), self.answers[key])
                self.assertEqual(response.context["next"], destination)
                self.assertNotIn("offer_buddy_tour", self.client.session)
                user.rider.refresh_from_db()
                self.assertFalse(user.rider.onboarded)
                self.assertFalse(RiderSkill.objects.filter(user=user).exists())

    def test_chat_rejects_external_next_and_requires_csrf(self):
        user = get_user_model().objects.create_user("anna")
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        data = {**self.answers, "via_chat": "1", "next": "//example.org/foo"}
        self.assertEqual(client.post(self.onboarding, data).status_code, 403)
        page = client.get(self.onboarding)
        data["csrfmiddlewaretoken"] = page.cookies[settings.CSRF_COOKIE_NAME].value
        response = client.post(self.onboarding, data, follow=True)
        self.assertRedirects(response, self.dashboard)
        self.assertTrue(response.context["offer_buddy_tour"])


class PasskeyTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("anna", password=PASSWORD)
        self.user.rider.onboarded = True
        self.user.rider.save(update_fields=["onboarded"])
        self.credential_id = b"boardlog-test-platform-key"
        self.private_key = ec.generate_private_key(ec.SECP256R1())

    def post_json(self, url_name, payload, client=None):
        test_client = client if client is not None else self.client
        return test_client.post(reverse(f"accounts:{url_name}"), payload, content_type="application/json")

    def client_data(self, operation, challenge, origin=None):
        return json.dumps({
            "type": f"webauthn.{operation}", "challenge": challenge,
            "origin": origin or settings.APP_ORIGIN, "crossOrigin": False,
        }).encode("utf-8")

    def credential(self, response):
        encoded_id = bytes_to_base64url(self.credential_id)
        return {
            "id": encoded_id, "rawId": encoded_id, "type": "public-key", "authenticatorAttachment": "platform",
            "response": {key: bytes_to_base64url(value) for key, value in response.items()},
        }

    def register_key(self):
        public_key = self.private_key.public_key().public_numbers()
        cose_key = cbor2.dumps({
            1: 2, 3: -7, -1: 1, -2: public_key.x.to_bytes(32, "big"), -3: public_key.y.to_bytes(32, "big"),
        })
        auth_data = (
            hashlib.sha256(settings.PASSKEY_RP_ID.encode()).digest()
            + b"\x45" + bytes(4) + bytes(16)
            + len(self.credential_id).to_bytes(2, "big") + self.credential_id + cose_key
        )
        self.client.force_login(self.user)
        options = self.post_json("passkey_registration_options", {}).json()["publicKey"]
        self.assertEqual(options["authenticatorSelection"]["authenticatorAttachment"], "platform")
        self.assertEqual(options["authenticatorSelection"]["residentKey"], "required")
        challenge = options["challenge"]
        payload = {
            "challenge": challenge,
            "credential": self.credential({
                "clientDataJSON": self.client_data("create", challenge),
                "attestationObject": cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data}),
            }),
        }
        response = self.post_json("passkey_registration_verify", payload)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["redirect"], reverse("accounts:profile"))
        self.assertEqual(self.post_json("passkey_registration_verify", payload).status_code, 400)
        self.client.post(reverse("accounts:logout"))
        return self.user.passkeys.get()

    def login_payload(self, client=None, *, origin=None, rp_id=None, user_handle=None, sign_count=1):
        options = self.post_json("passkey_login_options", {}, client).json()["publicKey"]
        self.assertFalse(options.get("allowCredentials"))
        self.assertEqual(options["userVerification"], "required")
        challenge = options["challenge"]
        client_data = self.client_data("get", challenge, origin)
        auth_data = hashlib.sha256((rp_id or settings.PASSKEY_RP_ID).encode()).digest() + b"\x05" + sign_count.to_bytes(4, "big")
        signed = auth_data + hashlib.sha256(client_data).digest()
        signature = self.private_key.sign(signed, ec.ECDSA(hashes.SHA256()))
        return {
            "challenge": challenge,
            "credential": self.credential({
                "clientDataJSON": client_data, "authenticatorData": auth_data, "signature": signature,
                "userHandle": user_handle or self.user.rider.passkey_handle.bytes,
            }),
        }

    def test_round_trip_requires_a_valid_assertion_and_updates_the_counter(self):
        passkey = self.register_key()
        payload = self.login_payload()
        payload["next"] = "/trips/invite/example/"
        response = self.post_json("passkey_login_verify", payload)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["redirect"], payload["next"])
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))
        passkey.refresh_from_db()
        self.assertEqual(passkey.sign_count, 1)
        self.assertIsNotNone(passkey.last_used_at)
        self.client.post(reverse("accounts:logout"))
        self.assertEqual(self.post_json("passkey_login_verify", self.login_payload(sign_count=1)).status_code, 400)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_wrong_origin_relying_party_and_handle_are_rejected(self):
        self.register_key()
        for fields in ({"origin": "https://example.net"}, {"rp_id": "example.net"}, {"user_handle": b"wrong-handle"}):
            with self.subTest(fields=fields):
                self.assertEqual(self.post_json("passkey_login_verify", self.login_payload(**fields)).status_code, 400)
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_challenge_is_bound_to_session_and_expiry(self):
        self.register_key()
        payload = self.login_payload()
        other = Client()
        self.post_json("passkey_login_options", {}, other)
        self.assertEqual(self.post_json("passkey_login_verify", payload, other).status_code, 400)
        self.assertTrue(PasskeyChallenge.objects.filter(pk=payload["challenge"]).exists())
        PasskeyChallenge.objects.filter(pk=payload["challenge"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.post_json("passkey_login_verify", payload).status_code, 400)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_passkeys_are_owned_and_endpoints_require_csrf(self):
        passkey = self.register_key()
        other_user = get_user_model().objects.create_user("boris", password=PASSWORD)
        self.client.force_login(other_user)
        remove = reverse("accounts:passkey_remove", args=[passkey.pk])
        self.assertEqual(self.client.post(remove).status_code, 404)
        self.assertTrue(Passkey.objects.filter(pk=passkey.pk).exists())
        self.assertEqual(self.post_json("passkey_login_options", {}, Client(enforce_csrf_checks=True)).status_code, 403)
        self.client.force_login(self.user)
        self.assertRedirects(self.client.post(remove), reverse("accounts:profile"))
        self.assertFalse(Passkey.objects.filter(pk=passkey.pk).exists())
