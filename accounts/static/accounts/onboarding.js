import { createVoice } from "../buddy-voice.js";
import { matchAnswer } from "./answers.js";

const chat = document.getElementById("buddy-chat");
const find = (selector) => chat.querySelector(selector);
const form = document.getElementById("assessment");
const ordinary = document.getElementById("ordinary");
const toggle = document.getElementById("switch-mode");
const history = find(".chat-history");
const intro = find("[data-intro]");
const question = find("[data-question]");
const options = find("[data-options]");
const actions = find(".chat-actions");
const confirm = find("[data-confirm]");
const skip = find("[data-skip]");
const submit = find("[data-submit]");
const composer = find(".chat-composer");
const send = find("[data-send]");
const draft = find("[data-draft]");
const voice = createVoice(chat);

// The existing Django form remains the single source of confirmed answers.
const fields = Array.from(form.querySelectorAll("select"), (input) => ({
  name: input.name,
  prompt: input.labels[0].textContent.trim(),
  choices: Array.from(input.options).filter((o) => o.value).map((o) => ({ value: o.value, label: o.label })),
  read: () => input.value ? [input.value] : [],
  write: ([value]) => { input.value = value; },
}));
const checks = Array.from(form.querySelectorAll('[name="skills"]'));
const skills = {
  name: "skills",
  prompt: form.querySelector("legend").textContent.trim(),
  choices: checks.map((c) => ({ value: c.value, label: c.labels[0].textContent.trim() })),
  read: () => checks.filter((c) => c.checked).map((c) => c.value),
  write: (values) => checks.forEach((c) => { c.checked = values.includes(c.value); }),
};
fields.push(skills);

const clarification = {
  experience: "Сколько дней или сезонов вы катались?",
  technique: "Как проходят ваши повороты на склоне?",
  terrain: "На каких трассах вам комфортно?",
  skills: "Какие навыки вы уже освоили?",
};

let current;
let skillsAnswered = false;
let proposal = [];

function labels(field, values) {
  return field.choices.filter((c) => values.includes(c.value)).map((c) => c.label).join(", ");
}

function button(label, handler) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = label;
  b.addEventListener("click", handler);
  return b;
}

function remember(answer, promptText = question.textContent) {
  const prompt = document.createElement("p");
  prompt.textContent = promptText;
  const reply = document.createElement("p");
  reply.textContent = answer;
  history.append(prompt, reply);
  history.hidden = false;
  history.scrollTop = history.scrollHeight;
}

function speak(lead, prompt, focus = true) {
  intro.textContent = lead;
  intro.hidden = !lead;
  question.textContent = prompt;
  voice.say([lead, prompt].filter(Boolean).join(" "));
  if (focus) {
    question.focus({ preventScroll: true });
    find(".chat-scene").scrollIntoView({ block: "nearest" });
  }
}

function accept(values) {
  current.write(values);
  if (current === skills) skillsAnswered = true;
  if (current !== skills && proposal.length) {
    remember("Да", `Запишем «${labels(current, values)}»?`);
  } else {
    remember(labels(current, values) || "Пропустить", current.prompt);
  }
  advance();
}

function advance(focus = true) {
  const next = fields.find((field) => field !== skills && !field.read().length);
  show(next || (skillsAnswered ? null : skills), focus);
}

function show(field, focus = true) {
  current = field;
  proposal = [];
  options.hidden = false;
  options.replaceChildren();
  options.className = field === skills ? "skill-options" : field ? "chat-choices" : "chat-review";
  actions.hidden = field !== skills;
  confirm.textContent = "Готово";
  skip.textContent = "Пропустить";
  submit.hidden = submit.disabled = Boolean(field);
  composer.hidden = !field;
  draft.value = "";
  send.disabled = true;
  const step = field ? fields.indexOf(field) + 1 : fields.length;
  find("[data-progress]").textContent = field ? `Вопрос ${step} из ${fields.length}` : "Проверка";
  find(".chat-track").style.setProperty("--progress", step / fields.length);

  if (!field) {
    for (const item of fields) {
      const answer = labels(item, item.read()) || "Не выбраны";
      const row = button(answer, () => show(item));
      const title = document.createElement("strong");
      title.textContent = item.prompt;
      row.prepend(title);
      row.setAttribute("aria-label", `Изменить. ${item.prompt} ${answer}`);
      options.append(row);
    }
    speak("Нажмите на ответ, если хотите его изменить.", "Всё верно?", focus);
    return;
  }

  for (const { value, label } of field.choices) {
    if (field !== skills) {
      options.append(button(label, () => accept([value])));
    } else {
      const item = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = value;
      box.checked = skills.read().includes(value);
      item.append(box, label);
      options.append(item);
    }
  }
  let lead = "";
  if (step === 1) lead = history.hidden ? "Привет, я Бадди! Помогу выбрать стартовый уровень." : "Уточним опыт.";
  if (field === skills) lead = "Выберите несколько или пропустите этот шаг.";
  speak(lead, field.prompt, focus);
}

draft.addEventListener("input", () => { send.disabled = !draft.value.trim(); });
composer.addEventListener("submit", (event) => {
  event.preventDefault();
  const answer = draft.value.trim();
  if (!answer || !current) return;
  remember(answer);
  proposal = matchAnswer(current.name, answer, current.choices);
  if (!proposal.length) {
    speak("Хочу уточнить. Можно выбрать вариант ниже.", clarification[current.name]);
    draft.focus();
    draft.select();
    return;
  }
  if (current === skills) {
    for (const box of options.querySelectorAll("input")) box.checked = proposal.includes(box.value);
    draft.value = "";
    send.disabled = true;
    speak("Проверьте отметки и нажмите «Готово».", labels(current, proposal));
  } else {
    options.hidden = composer.hidden = true;
    actions.hidden = false;
    confirm.textContent = "Да";
    skip.textContent = "Изменить";
    speak("Так и запишем?", labels(current, proposal));
  }
});

skip.addEventListener("click", () => {
  if (current === skills) return accept([]);
  const previous = draft.value;
  show(current);
  draft.value = previous;
  send.disabled = false;
  draft.focus();
  draft.select();
});
confirm.addEventListener("click", () => {
  if (current === skills) accept(Array.from(options.querySelectorAll(":checked"), (box) => box.value));
  else accept(proposal);
});

function setMode(useChat, focus) {
  toggle.textContent = useChat ? "Обычная анкета" : "Чат с Бадди";
  ordinary.hidden = useChat;
  chat.hidden = !useChat;
  if (useChat) {
    skillsAnswered = skillsAnswered || Boolean(skills.read().length);
    advance(focus);
  } else {
    voice.stop();
    submit.disabled = true;
    if (focus) form.querySelector("select").focus();
  }
}

toggle.addEventListener("click", () => setMode(chat.hidden, true));
document.querySelector(".menu-button").addEventListener("menu-toggle", voice.stop);
options.addEventListener("change", voice.stop);
form.addEventListener("submit", voice.stop);
window.addEventListener("pagehide", () => {
  history.replaceChildren();
  history.hidden = true;
  draft.value = "";
  send.disabled = true;
});
setMode(!form.hasAttribute("data-errors"), false);
toggle.hidden = false;
