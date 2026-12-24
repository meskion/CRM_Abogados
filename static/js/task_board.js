(() => {
  const board = document.querySelector(".task-board");
  if (!board) return;
  let dragged = null;

  board.addEventListener("dragstart", (event) => {
    const card = event.target.closest('.task-card[draggable="true"]');
    if (!card) return;
    dragged = card;
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", "task");
    card.classList.add("task-dragging");
  });
  board.addEventListener("dragover", (event) => {
    const column = event.target.closest(".task-column");
    if (!dragged || !column) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
  });
  board.addEventListener("drop", (event) => {
    const column = event.target.closest(".task-column");
    if (!dragged || !column) return;
    event.preventDefault();
    const form = dragged.querySelector(".task-status-form");
    const select = form.querySelector('select[name="status"]');
    if (select.value !== column.dataset.status) {
      select.value = column.dataset.status;
      form.requestSubmit();
    }
  });
  board.addEventListener("dragend", () => {
    if (dragged) dragged.classList.remove("task-dragging");
    dragged = null;
  });
})();
