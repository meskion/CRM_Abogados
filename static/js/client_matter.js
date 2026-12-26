(() => {
  document.querySelectorAll("select[data-client-field]").forEach(matter => {
    const client = matter.form && matter.form.elements.namedItem(matter.dataset.clientField);
    if (!client) return;

    function filterMatters() {
      Array.from(matter.options).forEach(option => {
        if (!option.value) return;
        const available = !!client.value && option.dataset.clientId === client.value;
        option.hidden = !available;
        option.disabled = !available;
        if (!available && option.selected) matter.value = "";
      });
    }

    client.addEventListener("change", filterMatters);
    filterMatters();
  });
})();
