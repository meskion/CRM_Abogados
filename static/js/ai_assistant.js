(() => {
  const form = document.querySelector("#assistant-question");
  if (!form) return;

  const matter = form.querySelector("#id_matter");
  const history = form.querySelector("#id_history");
  const historyBox = document.querySelector("#assistant-history-container");
  const historyText = document.querySelector("#assistant-history");
  const warning = document.querySelector("#assistant-storage-warning");
  const storageKey = () => `ai-assistant:${form.dataset.session}:${matter.value}`;

  function displayHistory() {
    historyText.textContent = history.value;
    historyBox.hidden = !history.value;
  }

  function loadHistory() {
    try {
      history.value = matter.value ? sessionStorage.getItem(storageKey()) || "" : "";
    } catch (error) {
      if (!(error instanceof DOMException)) throw error;
      warning.hidden = false;
      history.value = "";
    }
    displayHistory();
  }

  if (form.dataset.newHistory === "true" && matter.value) {
    try {
      sessionStorage.setItem(storageKey(), history.value);
    } catch (error) {
      if (!(error instanceof DOMException)) throw error;
      warning.hidden = false;
    }
    displayHistory();
  } else if (!history.value) {
    loadHistory();
  } else {
    displayHistory();
  }

  matter.addEventListener("change", loadHistory);
  document.querySelector("#assistant-clear").addEventListener("click", () => {
    try {
      sessionStorage.removeItem(storageKey());
    } catch (error) {
      if (!(error instanceof DOMException)) throw error;
      warning.hidden = false;
    }
    history.value = "";
    displayHistory();
  });
})();
