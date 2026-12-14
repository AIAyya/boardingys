"""Exercise the local Boardlog site in Chromium with a temporary SQLite database.

From the repository root, with the Django requirements already installed:

    python -m pip install playwright
    python -m playwright install chromium
    python tests/browser_smoke.py

Use --chromium /path/to/chromium to run an available Chromium installation.
Use --django-python .venv/bin/python if Django and Playwright use separate Python installations.
The development server binds to loopback port 3014 and shuts down when the script exits.
"""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import parse_qs, unquote_plus, urlsplit
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from browser_tour import check_replay, check_tour
from browser_voice import VOICE_MARKER, check_voice, install_voice


ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
PORT = 3014
ORIGIN = f"http://localhost:{PORT}"
PASSWORD = "Harbor-Scarf-Powder-184!"
TRIP = "Февральский выезд"
RIDE = "Северный склон"
SKILL = "Остановка на двух кантах"


@contextmanager
def development_server(python):
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((HOST, PORT))
    with TemporaryDirectory(prefix="boardlog-browser-") as directory:
        config = {
            **os.environ,
            "APP_ORIGIN": ORIGIN,
            "DB_PATH": str(Path(directory) / "smoke.sqlite3"),
            "DEBUG": "1",
            "DJANGO_SETTINGS_MODULE": "config.settings",
            "SECRET_KEY": "boardlog-browser-test-only",
            "TIME_ZONE": "UTC",
        }
        manage = [python, str(ROOT / "manage.py")]
        subprocess.run([*manage, "migrate", "--noinput", "--verbosity", "0"], cwd=ROOT, env=config, check=True)
        with (Path(directory) / "server.log").open("w+", encoding="utf-8") as log:
            server = subprocess.Popen(
                [*manage, "runserver", f"{HOST}:{PORT}", "--noreload"],
                cwd=ROOT,
                env=config,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                wait_for_server(server)
                yield
            except BaseException:
                log.seek(0)
                print(log.read(), file=sys.stderr)
                raise
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def wait_for_server(server):
    deadline = time.monotonic() + 15
    while server.poll() is None and time.monotonic() < deadline:
        try:
            with urlopen(f"{ORIGIN}/healthz/", timeout=1) as response:
                if response.status == 200 and response.read() == b"ok\n":
                    return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"Boardlog did not start at {ORIGIN}")


def register(page, username, name):
    page.get_by_role("heading", name="Создать аккаунт").wait_for()
    expect(page.locator(".buddy-rider")).to_have_count(0)
    page.locator('[name="first_name"]').fill(name)
    page.locator('[name="username"]').fill(username)
    page.locator('[name="password1"]').fill(PASSWORD)
    page.locator('[name="password2"]').fill(PASSWORD)
    page.get_by_role("button", name="Зарегистрироваться", exact=True).click()
    expect(page.get_by_role("heading", name="Ваш стартовый уровень")).to_be_visible()


def ordinary_form(page):
    page.locator('[name="experience"]').select_option("3")
    page.locator('[name="technique"]').select_option("2")
    page.locator('[name="terrain"]').select_option("1")
    page.get_by_role("button", name="Продолжить", exact=True).click()
    expect(page).to_have_url(ORIGIN + "/")
    expect(page.locator("#buddy-tour")).to_be_hidden()


def check_onboarding(browser, mobile):
    size = {"width": 390, "height": 844} if mobile else {"width": 1440, "height": 960}
    context = browser.new_context(base_url=ORIGIN, viewport=size, is_mobile=mobile, has_touch=mobile,
                                  reduced_motion="reduce" if mobile else "no-preference")
    page = context.new_page()
    errors = []
    requests = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    install_voice(page)
    page.goto("/accounts/register/")
    page.locator("#accept-cookie").click()
    register(page, f"buddy-{size['width']}", "Саша")
    chat = page.locator("#buddy-chat")
    expect(chat.locator(".buddy-rider")).to_be_visible()
    if mobile:
        assert not chat.evaluate("el => el.getAnimations({subtree:true}).length")
        expect(chat.locator("[data-mic]")).to_be_in_viewport()
    assert_no_horizontal_overflow(page)
    page.on("request", lambda r: requests.append((r.method, r.url, r.post_data or "")))
    check_voice(page)
    chat.get_by_role("button", name="Связываю повороты на пологом склоне").click()
    draft = chat.locator("[data-draft]")
    draft.fill("На трассах")
    draft.press("Enter")
    expect(chat.locator("[data-question]")).to_contain_text("каких трассах")
    expect(page.locator('[name="terrain"]')).to_have_value("")
    draft.fill("На простых подготовленных")
    draft.press("Enter")
    chat.locator("[data-skip]").click()
    expect(draft).to_have_value("На простых подготовленных")
    draft.press("Enter")
    chat.locator("[data-confirm]").click()

    if mobile:
        chat.locator("[data-mic]").click()
        page.locator(".menu-button").click()
        assert page.evaluate("!mockVoice.attempt.active")
        page.keyboard.press("Escape")
    chat.locator("[data-mic]").click()
    chat.locator('[value="edge-stop"]').check()
    assert page.evaluate("!mockVoice.attempt.active")
    page.evaluate("mockVoice.attempt.result('Поздний ответ')")
    expect(draft).to_have_value("")
    draft.fill("Останавливаюсь на обоих кантах, держу баланс на плоской доске, олли пока не умею")
    draft.press("Enter")
    expect(chat.locator("input:checked")).to_have_count(2)
    expect(chat.locator('[value="ollie"]')).not_to_be_checked()
    chat.locator('[value="flat-balance"]').uncheck()
    chat.locator("[data-confirm]").click()
    review = chat.locator(".chat-review")
    expect(review).to_contain_text(SKILL)
    review.get_by_role("button", name=re.compile("Где вам комфортно")).click()
    chat.get_by_role("button", name="На трассах средней сложности").click()
    expect(review).to_contain_text("На трассах средней сложности")
    expect(review).to_contain_text(SKILL)
    assert_no_horizontal_overflow(page)
    assert not any(method == "POST" for method, _, _ in requests)
    chat.locator("[data-submit]").click()
    expect(page).to_have_url(ORIGIN + "/")

    payload, = [parse_qs(body) for method, _, body in requests if method == "POST"]
    assert payload.pop("csrfmiddlewaretoken")
    assert payload == {"experience": ["3"], "technique": ["2"], "terrain": ["3"],
                       "skills": ["edge-stop"], "via_chat": ["1"]}
    stores = page.evaluate("JSON.stringify([localStorage, sessionStorage, document.cookie])")
    for phrase in (VOICE_MARKER, "Катаюсь второй сезон", "держу баланс"):
        assert phrase not in stores
        assert all(phrase not in unquote_plus(url + body) for _, url, body in requests)
    check_tour(page, mobile)
    page.locator('[name="place"]').fill(RIDE)
    page.locator('[name="hours"]').fill("1:30")
    page.get_by_role("button", name="Сохранить катание").click()
    expect(page.get_by_role("heading", name=re.compile(RIDE))).to_be_visible()
    check_dashboard_hours(page, "1,5")
    assert not errors, errors
    context.close()


def check_passkey(page):
    cdp = page.context.new_cdp_session(page)
    cdp.send("WebAuthn.enable")
    authenticator = cdp.send("WebAuthn.addVirtualAuthenticator", {
        "options": {
            "protocol": "ctap2",
            "transport": "internal",
            "hasResidentKey": True,
            "hasUserVerification": True,
            "isUserVerified": True,
            "automaticPresenceSimulation": True,
        },
    })["authenticatorId"]
    try:
        page.goto("/accounts/profile/")
        verify_path = "/accounts/passkeys/register/verify/"
        with page.expect_response(lambda response: urlsplit(response.url).path == verify_path) as registration:
            page.get_by_role("button", name="Добавить ключ доступа").click()
        assert registration.value.ok, registration.value.text()
        expect(page.get_by_role("button", name="Удалить", exact=True)).to_be_visible()
        credentials = cdp.send("WebAuthn.getCredentials", {"authenticatorId": authenticator})["credentials"]
        assert len(credentials) == 1
        assert credentials[0]["isResidentCredential"]
        page.get_by_role("button", name="Выйти", exact=True).click()
        expect(page).to_have_url(f"{ORIGIN}/accounts/login/")
        verify_path = "/accounts/passkeys/login/verify/"
        with page.expect_response(lambda response: urlsplit(response.url).path == verify_path) as authentication:
            page.get_by_role("button", name="Войти с ключом доступа").click()
        assert authentication.value.ok, authentication.value.text()
        expect(page).to_have_url(f"{ORIGIN}/")
        main = page.get_by_role("main")
        expect(main.get_by_role("heading", name="Обзор сезона", exact=False)).to_be_visible()
        page.goto("/accounts/profile/")
        expect(page.get_by_text("Последний вход", exact=False)).to_be_visible()
    finally:
        cdp.send("WebAuthn.removeVirtualAuthenticator", {"authenticatorId": authenticator})
        cdp.detach()


def assert_no_horizontal_overflow(page):
    widths = page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    assert widths[0] <= widths[1], f"{page.url} overflows horizontally: {widths}"


def check_dashboard_layout(page, *, mobile):
    page.goto("/")
    expect(page.locator(".buddy-rider")).to_have_count(0)
    page.get_by_role("button", name="Понятно", exact=True).click()
    expect(page.get_by_role("heading", name="Обзор сезона", exact=False)).to_be_visible()
    assert_no_horizontal_overflow(page)

    hero = page.get_by_role("region", name="Дневник райдера")
    background = hero.evaluate("(hero) => getComputedStyle(hero).backgroundImage")
    asset = re.search(r'url\("([^"]+/static/art/hero(?:-mobile)?\.webp)"\)', background)
    assert asset, background
    assert page.request.get(asset.group(1)).ok

    sidebar = page.locator("#sidebar")
    menu = page.get_by_role("button", name="Открыть меню")
    if mobile:
        expect(menu).to_be_visible()
        expect(menu).to_have_attribute("aria-expanded", "false")
        assert sidebar.evaluate("(element) => element.getBoundingClientRect().right") <= 1
        menu.focus()
        page.keyboard.press("Tab")
        assert not sidebar.evaluate("(element) => element.contains(document.activeElement)")
        menu.click()
        expect(menu).to_have_attribute("aria-expanded", "true")
        expect(sidebar.get_by_role("navigation")).to_be_in_viewport()
        page.keyboard.press("Escape")
        expect(menu).to_have_attribute("aria-expanded", "false")
        expect(menu).to_be_focused()
    else:
        expect(menu).to_be_hidden()
        expect(sidebar.get_by_role("navigation")).to_be_in_viewport()

    activity = page.get_by_role("heading", name="Активность").locator("..")
    activity.get_by_role("button", name="Каталки", exact=True).click()
    expect(activity.get_by_role("button", name="Каталки", exact=True)).to_have_attribute("aria-pressed", "true")


def create_trip(owner):
    owner.goto("/trips/")
    owner.get_by_role("link", name="Создать поездку", exact=True).click()
    owner.locator('[name="name"]').fill(TRIP)
    owner.locator('[name="resort"]').fill("Шерегеш")
    owner.get_by_role("button", name="Создать поездку").click()
    expect(owner.get_by_role("heading", name=TRIP)).to_be_visible()
    trip_path = urlsplit(owner.url).path
    owner.get_by_role("button", name="Создать ссылку").click()
    invite_url = owner.get_by_label("Ссылка-приглашение").input_value()
    assert urlsplit(invite_url).netloc == f"localhost:{PORT}", invite_url
    return trip_path, urlsplit(invite_url).path


def check_invite(guest, trip_path, invite_path):
    guest.goto(invite_path)
    expect(guest.get_by_role("heading", name="Приглашение в поездку")).to_be_visible()
    guest.get_by_role("link", name="Создать аккаунт", exact=True).click()
    assert parse_qs(urlsplit(guest.url).query)["next"] == [invite_path], guest.url
    register(guest, "witness-smoke", "Кира")
    assert parse_qs(urlsplit(guest.url).query)["next"] == [invite_path]
    guest.get_by_role("button", name="Катаюсь один или два сезона").click()
    guest.get_by_role("button", name="Связываю повороты на пологом склоне").click()
    guest.locator("#switch-mode").click()
    expect(guest.locator('[name="experience"]')).to_have_value("3")
    expect(guest.locator('[name="technique"]')).to_have_value("2")
    guest.locator('[name="terrain"]').select_option("1")
    guest.locator("#switch-mode").click()
    expect(guest.locator("[data-question]")).to_have_text("Какие навыки уже есть?")
    guest.get_by_role("button", name="Пропустить").click()
    expect(guest.locator(".chat-review")).to_contain_text("Не выбраны")
    guest.get_by_role("button", name="Продолжить").click()
    expect(guest).to_have_url(ORIGIN + invite_path)
    check_replay(guest)
    assert guest.goto(trip_path).status == 404, guest.url
    guest.goto(invite_path)
    guest.get_by_role("button", name="Принять приглашение").click()
    expect(guest).to_have_url(ORIGIN + trip_path)
    expect(guest.get_by_role("heading", name=TRIP)).to_be_visible()
    expect(guest.get_by_role("region", name="Участники").get_by_text("Кира", exact=True)).to_be_visible()
    assert_no_horizontal_overflow(guest)


def connect_riders(owner, guest):
    owner.goto("/trips/friends/")
    owner.get_by_role("button", name="Создать ссылку").click()
    invite_url = owner.get_by_label("Ссылка-приглашение").input_value()
    guest.goto(invite_url)
    guest.get_by_role("button", name="Принять приглашение").click()
    expect(guest.get_by_role("heading", name="Друзья", exact=True)).to_be_visible()
    expect(guest.get_by_role("region", name="Мои друзья").get_by_text("Алекс", exact=True)).to_be_visible()


def check_dashboard_hours(page, value):
    page.goto("/")
    hours = page.get_by_role("link", name=re.compile("Время на склоне"))
    expect(hours.locator("strong")).to_have_text(re.compile(rf"^{re.escape(value)}\s*ч$"))


def check_shared_ride(owner, guest, trip_path):
    owner.goto(trip_path)
    owner.get_by_role("link", name="Добавить каталку").click()
    owner.locator('[name="place"]').fill(RIDE)
    owner.locator('[name="hours"]').fill("3:30")
    owner.get_by_role("checkbox", name=re.compile("Кира")).check()
    owner.get_by_role("button", name="Сохранить катание", exact=True).click()
    expect(owner.get_by_role("heading", name=re.compile(RIDE))).to_be_visible()
    ride_path = urlsplit(owner.url).path
    check_dashboard_hours(owner, "3,5")

    check_dashboard_hours(guest, "0")
    guest.goto(trip_path)
    expect(guest.get_by_role("link", name=RIDE)).to_be_visible()
    guest.get_by_role("link", name="Я тоже катался").click()
    guest.locator('[name="hours"]').fill("1:30")
    guest.get_by_role("button", name="Добавить в дневник").click()
    expect(guest).to_have_url(ORIGIN + ride_path)
    check_dashboard_hours(guest, "1,5")
    guest.goto(trip_path)
    expect(guest.get_by_text("Моё время · 1 ч 30 мин", exact=True)).to_be_visible()
    expect(guest.get_by_role("link", name="Я тоже катался")).to_have_count(0)
    check_dashboard_hours(owner, "3,5")


def check_witness(owner, guest, trip_path):
    owner.goto("/progress/")
    owner.get_by_role("link", name=re.compile(SKILL)).click()
    expect(owner.get_by_role("heading", name=SKILL)).to_be_visible()
    skill_path = urlsplit(owner.url).path
    ride = owner.locator('[name="ride"]')
    ride_option = ride.get_by_role("option").filter(has_text=RIDE)
    ride.select_option(value=ride_option.get_attribute("value"))
    owner.locator('[name="shared_with_trip"]').check()
    owner.get_by_role("button", name="Отметить освоенным").click()
    expect(owner.get_by_text("Навык отмечен как освоенный.", exact=True)).to_be_visible()

    guest.goto(trip_path)
    expect(guest.get_by_role("link", name=SKILL)).to_be_visible()
    guest.get_by_role("button", name="Видел, подтверждаю", exact=True).click()
    expect(guest).to_have_url(ORIGIN + trip_path)
    expect(guest.get_by_text("Подтверждено вами", exact=True)).to_be_visible()
    owner.goto(skill_path)
    confirmations = owner.get_by_role("region", name="Подтверждения", exact=True)
    expect(confirmations.get_by_text("Кира", exact=True)).to_be_visible()
    expect(confirmations.get_by_text("Подтверждено", exact=True)).to_be_visible()


def run_browser(chromium):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chromium)
        try:
            desktop = browser.new_context(base_url=ORIGIN, viewport={"width": 1440, "height": 960})
            mobile = browser.new_context(
                base_url=ORIGIN,
                viewport={"width": 390, "height": 844},
                device_scale_factor=2,
                is_mobile=True,
                has_touch=True,
            )
            owner, guest = desktop.new_page(), mobile.new_page()
            browser_errors = []

            def record_failed_response(response):
                image_failed = response.status >= 400 and response.request.resource_type == "image"
                if response.status >= 500 or image_failed:
                    browser_errors.append(f"{response.status} {response.url}")

            for page in (owner, guest):
                page.set_default_timeout(10_000)
                page.on("pageerror", lambda error: browser_errors.append(str(error)))
                page.on("response", record_failed_response)

            check_dashboard_layout(owner, mobile=False)
            check_dashboard_layout(guest, mobile=True)
            owner.goto("/accounts/register/")
            register(owner, "owner-smoke", "Алекс")
            owner.get_by_role("button", name="Обычная анкета").click()
            ordinary_form(owner)
            check_passkey(owner)
            trip_path, invite_path = create_trip(owner)
            check_invite(guest, trip_path, invite_path)
            check_shared_ride(owner, guest, trip_path)
            check_witness(owner, guest, trip_path)
            connect_riders(owner, guest)
            for mobile_size in (False, True):
                check_onboarding(browser, mobile_size)
            plain = browser.new_page(base_url=ORIGIN, java_script_enabled=False)
            plain.goto("/accounts/register/")
            register(plain, "no-script", "Яна")
            ordinary_form(plain)
            assert not browser_errors, browser_errors
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--chromium", help="Path to a local Chromium executable")
    parser.add_argument("--django-python", default=sys.executable, help="Python executable with Django installed")
    args = parser.parse_args()
    with development_server(args.django_python):
        run_browser(args.chromium)
    print("Browser smoke passed, including Buddy, simulated speech, tours, WebAuthn and shared rides.")


if __name__ == "__main__":
    main()
