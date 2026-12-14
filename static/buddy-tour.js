import { createVoice } from "./buddy-voice.js";

const steps = [
  ["record", "Укажите место, дату и время на склоне. Запись появится в дневнике."],
  ["journal", "Здесь вся история за сезон. Старые записи можно перенести через «Импорт заметок»."],
  ["progress", "На дорожной карте вы увидите, какой навык можно освоить следующим."],
  ["gear", "Нажмите «Новый сетап», чтобы добавить доску и настройки креплений."],
  ["trips", "Здесь можно создать поездку и позвать компанию."],
  ["friends", "Здесь вы найдёте ссылку, чтобы добавить друзей."],
];

const root = document.getElementById("buddy-tour");
const replay = location.hash === "#tour";
if (replay || root.hasAttribute("data-offer")) {
  if (replay) history.replaceState(history.state, "", location.pathname + location.search);
  startTour(replay);
}

function startTour(replay) {
  const voice = createVoice(root);
  const title = root.querySelector("h2");
  const description = root.querySelector("#tour-description");
  const back = root.querySelector("[data-back]");
  const next = root.querySelector("[data-next]");
  const menu = document.querySelector("[data-tour=menu]");
  const sidebar = document.getElementById("sidebar");
  const notice = document.getElementById("cookie-notice");
  const isOpen = () => menu.getAttribute("aria-expanded") === "true";
  const hero = document.querySelector(".hero");
  const mobile = matchMedia("(max-width: 800px)");
  let index = -1;
  let target;

  function clearTarget() {
    target?.classList.remove("tour-target");
    target?.removeAttribute("aria-describedby");
  }

  function finish() {
    clearTarget();
    root.hidden = true;
    voice.stop();
    if (isOpen()) {
      sidebar.querySelector(".menu-close").click();
    } else {
      (target || hero.querySelector("a") || document.getElementById("season")).focus();
    }
  }

  function showStep() {
    if (root.hidden || index < 0) return;
    clearTarget();
    const [key, tip] = steps[index];
    const waiting = index > 0 && mobile.matches && !isOpen();
    target = waiting ? menu : document.querySelector(`[data-tour="${key}"]`);
    if (!target?.offsetWidth || getComputedStyle(target).visibility === "hidden") target = null;

    // Inside the drawer keep both the link and the tour controls in its Tab order.
    if (!index) hero.after(root);
    else if (waiting) document.querySelector(".mobile-head").after(root);
    else if (mobile.matches) (target || sidebar.querySelector("nav")).after(root);
    else hero.before(root);

    root.dataset.pose = "point";
    root.querySelector("[data-step]").textContent = ` · ${index + 1} / ${steps.length}`;
    title.textContent = target ? target.getAttribute("aria-label") || target.textContent.trim() : "Раздел недоступен";
    description.textContent = !target ? "Можно перейти дальше или завершить экскурсию."
      : waiting ? "Нажмите на кнопку меню вверху справа. Я покажу, где найти разделы." : tip;
    back.textContent = index === 0 ? "Пропустить" : "Назад";
    next.hidden = waiting && !!target;
    next.textContent = index === steps.length - 1 ? "Готово" : "Дальше";
    target?.classList.add("tour-target");
    target?.setAttribute("aria-describedby", description.id);
    (target || title).focus({preventScroll: true});
    root.scrollIntoView({block: "nearest"});
    target?.scrollIntoView({block: "nearest"});
    voice.say(`${title.textContent}. ${description.textContent}`);
  }

  root.querySelector(".tour-close").onclick = finish;
  back.onclick = () => {
    if (index <= 0) return finish();
    index--;
    if (!index && isOpen()) sidebar.querySelector(".menu-close").click();
    showStep();
  };
  next.onclick = () => {
    if (index === steps.length - 1) return finish();
    index++;
    showStep();
  };
  menu.addEventListener("menu-toggle", () => {
    // Keep an unacknowledged cookie notice accessible in the open drawer.
    if (!root.hidden && isOpen()) sidebar.querySelector("nav").before(notice);
    else if (sidebar.contains(notice)) document.body.append(notice);
    if (index > 0) showStep();
    else if (isOpen()) voice.stop();
  });
  mobile.addEventListener("change", () => {
    if (!mobile.matches && isOpen()) {
      sidebar.querySelector(".menu-close").click();
    } else showStep();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !event.defaultPrevented && !root.hidden && !isOpen()) finish();
  });
  window.addEventListener("pagehide", () => {
    root.hidden = true;
    clearTarget();
  });
  root.hidden = false;
  if (replay) next.click();
  else {
    if (mobile.matches) hero.before(root);
    voice.say(`${title.textContent} ${description.textContent}`);
  }
}
