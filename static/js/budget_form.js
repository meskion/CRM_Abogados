(() => {
  const button = document.getElementById("add-budget-line");
  const lines = document.getElementById("budget-lines");
  const template = document.getElementById("empty-budget-line");
  const total = document.getElementById("id_lines-TOTAL_FORMS");
  const maximum = document.getElementById("id_lines-MAX_NUM_FORMS");
  if (!button || !lines || !template || !total || !maximum) return;

  const updateButton = () => { button.disabled = Number(total.value) >= Number(maximum.value); };
  button.hidden = false;
  updateButton();
  button.addEventListener("click", () => {
    const index = Number(total.value);
    if (index >= Number(maximum.value)) return;
    const content = template.innerHTML.replaceAll("__prefix__", String(index));
    lines.insertAdjacentHTML("beforeend", content);
    total.value = String(index + 1);
    updateButton();
  });
})();
