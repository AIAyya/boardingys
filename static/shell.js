(() => {
  const replay = document.getElementById("replay-tour");
  if (replay) replay.hidden = false;
  const sidebar = document.getElementById("sidebar");
  const menu = document.querySelector(".menu-button");
  const backdrop = document.querySelector(".backdrop");
  const closer = document.querySelector(".menu-close");
  function toggle(open) {
    document.body.classList.toggle("menu-open", open);
    menu.setAttribute("aria-expanded", String(open));
    backdrop.hidden = !open;
    if (open) closer.focus();
    else menu.focus();
    menu.dispatchEvent(new Event("menu-toggle"));
  }
  menu.addEventListener("click", () => toggle(true));
  [closer, backdrop].forEach((el) =>
    el.addEventListener("click", () => toggle(false)),
  );
  document.addEventListener("keydown", (e) => {
    if (!document.body.classList.contains("menu-open")) return;
    if (e.key === "Escape") {
      e.preventDefault();
      toggle(false);
    }
    if (e.key === "Tab") {
      const links = Array.from(sidebar.querySelectorAll("a,button")).filter(
        (el) => el.offsetWidth && !el.disabled,
      );
      if (e.shiftKey && document.activeElement === links[0]) {
        e.preventDefault();
        links.at(-1).focus();
      }
      if (!e.shiftKey && document.activeElement === links.at(-1)) {
        e.preventDefault();
        links[0].focus();
      }
    }
  });
  const notice = document.getElementById("cookie-notice");
  notice.hidden = document.cookie
    .split("; ")
    .includes("boardlog_cookie_notice=1");
  document.getElementById("accept-cookie").onclick = () => {
    document.cookie =
      "boardlog_cookie_notice=1; Max-Age=31536000; Path=/; SameSite=Lax" +
      (location.protocol === "https:" ? "; Secure" : "");
    notice.hidden = true;
  };
  document.getElementById("show-cookie").onclick = () => {
    notice.hidden = false;
    document.getElementById("accept-cookie").focus();
  };
})();
