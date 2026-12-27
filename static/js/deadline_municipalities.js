(() => {
  const form = document.getElementById("calculated-deadline-form");
  if (!form) return;

  const province = form.elements.namedItem("province");
  const municipality = form.elements.namedItem("municipality");
  const status = document.getElementById("municipality-status");
  const retry = document.getElementById("municipality-retry");
  let requestId = 0;
  let controller;
  let loading = false;

  function invalidatePreview() {
    const preview = form.querySelector("[data-deadline-preview]");
    const confirm = form.querySelector("[data-preview-confirm]");
    if (preview) preview.hidden = true;
    if (confirm) confirm.hidden = true;
  }

  async function loadMunicipalities() {
    const id = ++requestId;
    if (controller) controller.abort();
    controller = new AbortController();
    municipality.replaceChildren(new Option("Selecciona primero una provincia", ""));
    municipality.disabled = true;
    municipality.removeAttribute("aria-busy");
    retry.hidden = true;
    status.textContent = "";
    loading = false;

    if (!province.value) return;
    loading = true;
    municipality.setAttribute("aria-busy", "true");
    status.textContent = "Cargando municipios…";
    try {
      const url = new URL(form.dataset.municipalitiesUrl, window.location.origin);
      url.searchParams.set("province", province.value);
      const response = await fetch(url, {signal: controller.signal, headers: {"Accept": "application/json"}});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "No se pudieron cargar los municipios.");
      if (!Array.isArray(data.municipalities) || data.municipalities.length === 0 ||
          data.municipalities.some(name => typeof name !== "string" || !name)) {
        throw new Error("La respuesta de municipios no es válida.");
      }
      if (id !== requestId) return;
      municipality.replaceChildren(new Option("Selecciona un municipio", ""));
      data.municipalities.forEach(name => municipality.add(new Option(name, name)));
      municipality.disabled = false;
      status.textContent = "";
    } catch (error) {
      if (id !== requestId) return;
      status.textContent = error instanceof Error && error.name === "Error"
        ? error.message : "No se pudieron cargar los municipios. Inténtalo de nuevo.";
      retry.hidden = false;
    } finally {
      if (id === requestId) {
        loading = false;
        municipality.removeAttribute("aria-busy");
      }
    }
  }

  province.addEventListener("change", () => {
    invalidatePreview();
    loadMunicipalities();
  });
  municipality.addEventListener("change", invalidatePreview);
  retry.addEventListener("click", loadMunicipalities);
  form.addEventListener("submit", event => {
    if (loading) {
      event.preventDefault();
      status.textContent = "Espera a que termine la carga de municipios.";
    }
  });

  if (!province.value || status.textContent.trim()) {
    municipality.disabled = true;
    retry.hidden = !province.value;
  }
})();
