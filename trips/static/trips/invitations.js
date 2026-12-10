for (const invitation of document.querySelectorAll("[data-invitation]")) {
  const field = invitation.querySelector("[data-invitation-url]");
  const button = invitation.querySelector("[data-copy-invitation]");
  const status = invitation.querySelector("[data-copy-status]");

  button.hidden = false;
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(field.value);
      status.textContent = "Ссылка скопирована.";
    } catch (error) {
      field.focus();
      field.select();
      status.textContent = "Ссылка выделена. Скопируйте её вручную.";
    }
  });
}
