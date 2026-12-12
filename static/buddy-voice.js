// One controller serves the questionnaire or the tour. Only the former has a mic.
export function createVoice(root) {
  const sound = root.querySelector("[data-sound]");
  const repeat = root.querySelector("[data-repeat]");
  const status = root.querySelector("[data-voice-status]");
  let synth;
  try {
    // Chromium loads installed voices asynchronously after the first query.
    synth = window.speechSynthesis;
    synth?.getVoices();
  } catch {
    synth = null;
  }
  let text = "";
  let current = null;
  let startTimer;
  let enabled = false;

  function setSound(on, error = "") {
    enabled = on;
    sound.setAttribute("aria-pressed", String(on));
    repeat.disabled = !on;
    status.textContent = error;
  }

  function silence() {
    clearTimeout(startTimer);
    delete root.dataset.speaking;
    if (!current) return;
    // cancel() can itself trigger an error event from the previous utterance.
    current = null;
    synth.cancel();
  }

  function play() {
    silence();
    if (!enabled || !text || sound.disabled || document.hidden) return;
    try {
      const voice = synth?.getVoices().find((item) => /^ru(-|_|$)/i.test(item.lang));
      if (!voice) {
        setSound(false, "Русский голос недоступен. Подсказки остаются на экране.");
        return;
      }
      const line = new SpeechSynthesisUtterance(text);
      line.lang = "ru-RU";
      line.voice = voice;
      current = line;
      line.onstart = () => {
        if (current !== line) return;
        clearTimeout(startTimer);
        root.dataset.speaking = "true";
      };
      line.onend = () => {
        if (current !== line) return;
        current = null;
        silence();
      };
      // Some mobile browsers silently refuse playback after losing activation.
      line.onerror = () => {
        if (current !== line) return;
        silence();
        setSound(false, "Не удалось включить озвучку. Попробуйте ещё раз.");
      };
      startTimer = setTimeout(line.onerror, 5000);
      synth.speak(line);
    } catch {
      silence();
      setSound(false, "Озвучка недоступна. Подсказки остаются на экране.");
    }
  }

  setSound(false);
  sound.addEventListener("click", () => {
    setSound(!enabled);
    play();
  });
  repeat.addEventListener("click", play);

  const cancelMic = setupDictation(root, (listening) => {
    if (listening) silence();
    sound.disabled = listening;
    repeat.disabled = listening || !enabled;
  });

  function stop() {
    cancelMic();
    silence();
  }
  window.addEventListener("pagehide", stop);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stop();
  });
  return {
    say(message) {
      cancelMic();
      text = message;
      play();
    },
    stop,
  };
}

const noSpeech = "Не расслышал. Попробуйте ещё раз или напишите ответ.";
const recognitionErrors = {
  "not-allowed": "Доступ к микрофону запрещён.",
  "service-not-allowed": "Браузер запретил распознавание речи.",
  "audio-capture": "Микрофон недоступен.",
  "language-not-supported": "Браузер не распознаёт русскую речь.",
  "no-speech": noSpeech,
  network: "Ошибка сети. Не удалось распознать речь.",
};

function setupDictation(root, onListening) {
  const mic = root.querySelector("[data-mic]");
  if (!mic) return () => {};
  const status = root.querySelector("[data-mic-status]");
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!window.isSecureContext || !Recognition) {
    mic.disabled = true;
    status.textContent = window.isSecureContext
      ? "Браузер не поддерживает диктовку. Напишите ответ или выберите вариант."
      : "Для диктовки откройте сайт по HTTPS.";
    return () => {};
  }

  const draft = root.querySelector("[data-draft]");
  const stop = root.querySelector("[data-mic-stop]");
  const cancel = root.querySelector("[data-mic-cancel]");
  let active = null;
  let stopTimer;

  function finish(message = "") {
    status.textContent = message;
    if (!active) return;
    clearTimeout(stopTimer);
    const previous = active;
    active = null;
    delete root.dataset.listening;
    onListening(false);
    stop.hidden = cancel.hidden = true;
    mic.hidden = false;
    previous.abort();
  }

  mic.addEventListener("click", () => {
    if (active || document.hidden) return;
    try {
      const attempt = new Recognition();
      active = attempt;
      attempt.lang = "ru-RU";
      attempt.continuous = false;
      attempt.interimResults = false;
      attempt.onstart = () => {
        if (active === attempt && !stop.disabled) status.textContent = "Слушаю…";
      };
      attempt.onresult = (event) => {
        if (active !== attempt) return;
        const transcript = event.results[0]?.[0]?.transcript?.trim();
        if (!transcript) return finish(noSpeech);
        finish("Проверьте текст перед отправкой.");
        draft.value = transcript;
        draft.dispatchEvent(new Event("input", { bubbles: true }));
        draft.focus();
      };
      attempt.onerror = (event) => {
        if (active === attempt) finish(recognitionErrors[event.error] || noSpeech);
      };
      attempt.onend = () => {
        if (active === attempt) finish(noSpeech);
      };
      onListening(true);
      root.dataset.listening = "true";
      status.textContent = "Подключаю микрофон…";
      mic.hidden = true;
      stop.disabled = stop.hidden = cancel.hidden = false;
      stop.focus();
      attempt.start();
    } catch {
      finish("Не удалось включить микрофон. Напишите ответ или выберите вариант.");
    }
  });
  stop.addEventListener("click", () => {
    stop.disabled = true;
    status.textContent = "Распознаю…";
    stopTimer = setTimeout(() => finish(noSpeech), 8000);
    active.stop();
  });
  cancel.addEventListener("click", () => {
    finish();
    mic.focus();
  });
  draft.addEventListener("input", () => {
    if (active) finish();
  });
  return () => finish();
}
