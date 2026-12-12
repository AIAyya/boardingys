"""Browser checks for the guided tour, using an onboarded rider."""

from urllib.parse import urlsplit

from playwright.sync_api import expect


def replay_from_profile(page):
    page.goto("/accounts/profile/")
    level = page.locator(".account-facts dd").last.inner_text()
    page.get_by_role("link", name="Показать разделы").click()
    expect(page.locator("#buddy-tour")).to_be_visible()
    expect(page.locator(".tour-target")).to_have_text("Записать каталку")
    assert not urlsplit(page.url).fragment
    return level


def check_replay(page):
    page.goto("/")
    expect(page.locator("#buddy-tour")).to_be_hidden()
    level = replay_from_profile(page)
    page.keyboard.press("Escape")
    expect(page.locator("#buddy-tour")).to_be_hidden()
    expect(page.get_by_role("link", name="Записать каталку")).to_be_focused()
    page.goto("/accounts/profile/")
    expect(page.locator(".account-facts dd").last).to_have_text(level)
    page.goto("/")
    expect(page.locator("#buddy-tour")).to_be_hidden()


def check_tour(page, mobile):
    tour = page.locator("#buddy-tour")
    target = page.locator(".tour-target")
    forward = tour.get_by_role("button", name="Дальше")
    back = tour.get_by_role("button", name="Назад")
    menu = page.get_by_role("button", name="Открыть меню")
    expect(tour).to_be_visible()
    tour.get_by_role("button", name="Пропустить").click()
    page.reload()
    expect(tour).to_be_hidden()

    replay_from_profile(page)
    tour.get_by_role("button", name="Со звуком").click()
    assert page.evaluate("mockVoice.lines.at(-1).text.includes('Записать каталку')")
    forward.click()
    if mobile:
        expect(menu).to_be_focused()
        page.get_by_role("button", name="Использование cookie").click()
        menu.click()
        expect(page.locator("#sidebar #cookie-notice")).to_be_visible()
        expect(page.locator("#sidebar #buddy-tour")).to_be_visible()
        expect(target).to_have_text("Дневник")
        page.keyboard.press("Tab")
        expect(tour.locator("[data-sound]")).to_be_focused()
        page.keyboard.press("Escape")
        expect(menu).to_be_focused()
        menu.click()
    expect(target).to_have_text("Дневник")
    forward.click()
    expect(target).to_have_text("Мой прогресс")
    back.click()
    for label in ("Дневник", "Мой прогресс", "Мой сетап", "Поездки", "Друзья"):
        expect(target).to_have_text(label)
        expect(target).to_be_in_viewport()
        expect(tour.get_by_role("heading")).to_have_text(label)
        assert page.evaluate("label => mockVoice.lines.at(-1).text.includes(label)", label)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if label != "Друзья":
            forward.click()
    tour.get_by_role("button", name="Готово").click()
    expect(tour).to_be_hidden()
    expect(target).to_have_count(0)
    assert page.evaluate("!mockVoice.speaking && !mockVoice.overlap && !mockVoice.starts")
    page.reload()
    expect(tour).to_be_hidden()

    replay_from_profile(page)
    page.get_by_role("link", name="Мой прогресс", include_hidden=True, exact=True).evaluate("el => el.hidden = true")
    forward.click()
    if mobile:
        menu.click()
    forward.click()
    expect(tour.get_by_role("heading")).to_have_text("Раздел недоступен")
    expect(target).to_have_count(0)
    back.click()
    back.click()
    expect(target).to_have_text("Записать каталку")
    target.click()
    expect(page).to_have_url("/journal/new/")
