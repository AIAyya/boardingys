document
  .getElementById("season")
  .addEventListener("change", (event) => event.target.form.submit());
document.querySelectorAll(".switch button").forEach((button) =>
  button.addEventListener("click", () => {
    const metric = button.dataset.metric;
    document.querySelectorAll(".switch button").forEach((item) => {
      item.classList.toggle("active", item === button);
      item.setAttribute("aria-pressed", String(item === button));
    });
    document.querySelectorAll(".bar").forEach((bar) => {
      bar.style.setProperty("--height", bar.dataset[metric] + "%");
      bar.parentElement.dataset.tooltip =
        metric === "hours" ? bar.dataset.hlabel : bar.dataset.clabel;
    });
    document
      .querySelectorAll(".ticks span")
      .forEach((tick) => (tick.textContent = tick.dataset[metric]));
  }),
);
