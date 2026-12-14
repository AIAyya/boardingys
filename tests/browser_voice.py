"""Exercise both sides of the Web Speech API without recording or playing audio."""

from playwright.sync_api import expect


VOICE_MARKER = "Катаюсь седьмой сезон на Килиманджаро"
ANSWER = "Катаюсь второй сезон"


def install_voice(page):
    page.add_init_script("""
        const state = window.mockVoice = {
            lines: [], speaking: false, cancels: 0, voices: [{lang: "en-US"}, {lang: "ru-RU"}],
            starts: 0, overlap: false, attempt: null,
        };
        window.SpeechSynthesisUtterance = class {
            constructor(text) { this.text = text; }
        };
        Object.defineProperty(window, "speechSynthesis", {value: {
            getVoices() { return state.voices; },
            speak(line) {
                state.overlap ||= state.speaking || !!state.attempt?.active;
                state.lines.push(line);
                state.speaking = true;
                line.onstart();
            },
            cancel() {
                state.cancels++;
                state.speaking = false;
                state.lines.at(-1)?.onerror({error: "canceled"});
            },
        }});
        window.SpeechRecognition = class {
            start() {
                state.overlap ||= state.speaking;
                state.attempt = this;
                state.starts++;
                this.active = true;
                this.onstart();
            }
            stop() { this.stopped = true; }
            abort() { this.active = false; this.onend(); }
            result(transcript) { this.onresult({results: [[{transcript}]]}); }
        };
    """)


def typed_suggestion(page):
    # Open the same questionnaire in a browser without either speech API.
    fallback = page.context.new_page()
    try:
        fallback.add_init_script("""
            for (const key of ["speechSynthesis", "SpeechRecognition", "webkitSpeechRecognition"])
                Object.defineProperty(window, key, {value: undefined});
        """)
        fallback.goto(page.url)
        expect(fallback.locator("[data-mic]")).to_be_disabled()
        expect(fallback.locator("[data-mic-status]")).to_contain_text("не поддерживает")
        fallback.locator("[data-sound]").click()
        expect(fallback.locator("[data-voice-status]")).to_contain_text("недоступен")
        fallback.locator("[data-draft]").fill(ANSWER)
        fallback.locator("[data-send]").click()
        expect(fallback.locator("[data-confirm]")).to_be_visible()
        return fallback.locator("[data-question]").inner_text()
    finally:
        fallback.close()


def check_voice(page):
    """Start at experience and leave the chat on the technique question."""
    chat = page.locator("#buddy-chat")
    sound, repeat = chat.locator("[data-sound]"), chat.locator("[data-repeat]")
    mic, status = chat.locator("[data-mic]"), chat.locator("[data-mic-status]")
    draft = chat.locator("[data-draft]")
    experience = page.locator('[name="experience"]')
    expect(chat).to_be_visible()
    expected = typed_suggestion(page)

    assert page.evaluate("!mockVoice.lines.length && !mockVoice.starts")
    sound.click()
    expect(chat).to_have_attribute("data-speaking", "true")
    repeat.click()
    assert page.evaluate("""mockVoice.lines.length === 2 && mockVoice.cancels === 1 &&
        mockVoice.lines[0].text === mockVoice.lines[1].text &&
        mockVoice.lines[0].voice.lang === 'ru-RU' && !mockVoice.starts""")
    page.evaluate("mockVoice.voices.pop()")
    repeat.click()
    expect(chat.locator("[data-voice-status]")).to_contain_text("недоступен")
    page.evaluate("mockVoice.voices.push({lang:'ru-RU'})")
    sound.click()

    mic.click()
    expect(status).to_contain_text("Слушаю")
    expect(repeat).to_be_disabled()
    expect(sound).to_be_disabled()
    assert page.evaluate("!mockVoice.speaking && mockVoice.attempt.lang === 'ru-RU'")
    chat.locator("[data-mic-cancel]").click()
    assert page.evaluate("!mockVoice.attempt.active")
    page.evaluate("mockVoice.attempt.result('Поздний ответ')")
    expect(draft).to_have_value("")

    mic.click()
    page.locator("#switch-mode").click()
    assert page.evaluate("!mockVoice.attempt.active && !mockVoice.speaking")
    page.locator("#switch-mode").click()
    mic.click()
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    assert page.evaluate("!mockVoice.attempt.active && !mockVoice.speaking")

    for reason, message in (("not-allowed", "запрещён"), ("no-speech", "Не расслышал"), ("network", "Ошибка сети")):
        mic.click()
        page.evaluate("error => mockVoice.attempt.onerror({error})", reason)
        expect(status).to_contain_text(message)
        expect(draft).to_be_editable()
        expect(experience).to_have_value("")

    mic.click()
    chat.locator("[data-mic-stop]").click()
    assert page.evaluate("mockVoice.attempt.stopped")
    starts = page.evaluate("mockVoice.starts")
    page.evaluate("text => mockVoice.attempt.result(text)", VOICE_MARKER)
    expect(draft).to_have_value(VOICE_MARKER)
    expect(experience).to_have_value("")
    draft.fill(ANSWER)
    chat.locator("[data-send]").click()
    expect(chat.locator("[data-question]")).to_have_text(expected)
    expect(experience).to_have_value("")
    chat.locator("[data-confirm]").click()
    expect(experience).to_have_value("3")
    assert page.evaluate("mockVoice.starts") == starts
    assert page.evaluate("!mockVoice.overlap && mockVoice.speaking")
    sound.click()
    assert page.evaluate("!mockVoice.speaking")
    page.evaluate("mockVoice.attempt.result('Устаревший ответ')")
    expect(draft).to_have_value("")
