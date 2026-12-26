(() => {
  const widget = document.querySelector("#assistant-widget");
  if (!widget) return;
  const launch = widget.querySelector("#assistant-launch");
  const panel = widget.querySelector("#assistant-chat");
  const close = widget.querySelector(".assistant-close");
  const matter = widget.querySelector("#assistant-matter");
  const transcript = widget.querySelector("#assistant-transcript");
  const form = widget.querySelector("#assistant-chat-form");
  const input = widget.querySelector("#assistant-message");
  const status = widget.querySelector("#assistant-status");
  const submit = form.querySelector("button[type=submit]");
  const csrf = form.querySelector("[name=csrfmiddlewaretoken]").value;
  const prefix = `ai-chat:${widget.dataset.session}:`;
  let loaded = false;
  let busy = false;
  let pending = null;
  let messages = [];
  let history = "";

  function showMessage(message) {
    const {label} = message;
    const text = message.draft
      ? `Para: ${message.draft.recipient}\nAsunto: ${message.draft.subject}\n\n${message.draft.body}`
      : message.text;
    const item = document.createElement("div");
    const type = label === "Tú" ? "user" : label === "Acción" || label === "Correo pendiente" ? "action" : "reply";
    item.className = `assistant-message assistant-message--${type}`;
    const heading = document.createElement("strong");
    heading.className = "assistant-message-label";
    heading.textContent = label;
    const content = document.createElement("div");
    content.className = "assistant-message-content";
    if (type === "reply" && window.marked && window.DOMPurify && window.DOMPurify.isSupported) {
      const html = window.marked.parse(text, {breaks: true});
      content.append(window.DOMPurify.sanitize(html, {
        RETURN_DOM_FRAGMENT: true,
        ALLOWED_TAGS: ["p", "br", "strong", "em", "del", "ul", "ol", "li", "blockquote", "pre", "code", "a", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "table", "thead", "tbody", "tr", "th", "td"],
        ALLOWED_ATTR: ["href", "title"],
        ALLOW_DATA_ATTR: false,
        ALLOW_ARIA_ATTR: false,
      }));
    } else {
      content.textContent = text;
      if (type === "reply") {
        const warning = document.createElement("p");
        warning.className = "assistant-format-warning";
        warning.textContent = "No se ha podido aplicar el formato; se muestra la respuesta como texto.";
        content.prepend(warning);
      }
    }
    item.append(heading, content);
    if (message.draft) {
      const controls = document.createElement("div");
      controls.className = "assistant-draft-controls";
      const confirm = document.createElement("button");
      confirm.type = "button";
      confirm.textContent = "Confirmar envío";
      confirm.disabled = busy;
      confirm.addEventListener("click", () => confirmEmail(message));
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.textContent = "Descartar";
      cancel.disabled = busy;
      cancel.addEventListener("click", () => {
        if (busy) return;
        delete message.draft;
        message.label = "Acción";
        message.text = "Borrador descartado; no se ha enviado el correo.";
        displayMessages();
        save();
      });
      controls.append(confirm, cancel);
      item.append(controls);
    }
    transcript.append(item);
    transcript.scrollTop = transcript.scrollHeight;
  }

  function displayMessages() {
    transcript.replaceChildren();
    messages.forEach(showMessage);
  }

  function save() {
    if (!matter.value) return;
    try {
      sessionStorage.setItem(prefix + matter.value, JSON.stringify({messages: messages.slice(-24), history, pending}));
      sessionStorage.setItem(prefix + "selected", matter.value);
    } catch (error) {
      if (!(error instanceof DOMException)) throw error;
      status.textContent = "No se puede conservar la conversación al cambiar de página.";
    }
  }

  function restore() {
    messages = [];
    history = "";
    pending = null;
    try {
      const saved = matter.value && sessionStorage.getItem(prefix + matter.value);
      if (saved) {
        const data = JSON.parse(saved);
        messages = Array.isArray(data.messages) ? data.messages : [];
        history = typeof data.history === "string" ? data.history : "";
        pending = data.pending || null;
      }
    } catch (error) {
      if (!(error instanceof DOMException || error instanceof SyntaxError)) throw error;
      status.textContent = "No se ha podido recuperar la conversación temporal.";
    }
    displayMessages();
  }

  async function loadMatters() {
    const response = await fetch(widget.dataset.mattersUrl, {credentials: "same-origin", headers: {"Accept": "application/json"}});
    if (!response.ok) throw new Error("No se pudieron cargar los expedientes.");
    const data = await response.json();
    data.matters.forEach(entry => {
      const option = document.createElement("option");
      option.value = entry.id;
      option.textContent = `${entry.reference} · ${entry.title}`;
      matter.append(option);
    });
    try {
      matter.value = sessionStorage.getItem(prefix + "selected") || "";
    } catch (error) {
      if (!(error instanceof DOMException)) throw error;
      status.textContent = "No se puede recuperar el expediente seleccionado.";
    }
    restore();
    loaded = true;
  }

  launch.addEventListener("click", async () => {
    panel.hidden = !panel.hidden;
    launch.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) {
      if (!loaded) {
        try { await loadMatters(); }
        catch (error) { status.textContent = "No se pudieron cargar los expedientes. Cierra y vuelve a abrir el chat."; }
      }
      matter.focus();
    }
  });
  close.addEventListener("click", () => { panel.hidden = true; launch.setAttribute("aria-expanded", "false"); launch.focus(); });
  panel.addEventListener("keydown", event => { if (event.key === "Escape") close.click(); });
  matter.addEventListener("change", () => { restore(); save(); });
  widget.querySelector("#assistant-clear-chat").addEventListener("click", () => {
    if (busy) return;
    messages = []; history = ""; pending = null; input.value = ""; status.textContent = "";
    displayMessages(); save();
  });

  async function confirmEmail(message) {
    if (busy || !message.draft) return;
    busy = true; submit.disabled = true; matter.disabled = true; status.textContent = "Enviando correo…";
    displayMessages();
    try {
      const response = await fetch(widget.dataset.confirmEmailUrl, {
        method: "POST", credentials: "same-origin",
        headers: {"Content-Type": "application/json", "X-CSRFToken": csrf, "Accept": "application/json"},
        body: JSON.stringify({
          matter: matter.value, token: message.draft.token,
          preview: {recipient: message.draft.recipient, subject: message.draft.subject, body: message.draft.body},
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "No se ha podido confirmar el envío.");
      delete message.draft;
      message.label = "Acción";
      message.text = `${result.action} (n.º ${result.id}). La entrega no está confirmada.`;
      status.textContent = "";
      save();
    } catch (error) {
      status.textContent = error instanceof TypeError
        ? "No se pudo confirmar el envío. Revisa los correos registrados antes de reintentar este mismo borrador."
        : error instanceof Error ? error.message : "No se ha podido confirmar el envío.";
    } finally {
      busy = false; submit.disabled = false; matter.disabled = false;
      displayMessages();
    }
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const question = input.value.trim();
    if (busy || !question) return;
    if (!matter.value) { status.textContent = "Selecciona un expediente."; return; }
    if (!pending || pending.question !== question) pending = {question, request_id: crypto.randomUUID()};
    busy = true; submit.disabled = true; matter.disabled = true; status.textContent = "Consultando…";
    save();
    try {
      const response = await fetch(widget.dataset.messageUrl, {
        method: "POST", credentials: "same-origin",
        headers: {"Content-Type": "application/json", "X-CSRFToken": csrf, "Accept": "application/json"},
        body: JSON.stringify({matter: matter.value, question, history, request_id: pending.request_id}),
      });
      const result = await response.json();
      const actions = (Array.isArray(result.actions) ? result.actions : []).map(action => action.draft ? ({
        label: "Correo pendiente",
        text: `Para: ${action.draft.recipient}\nAsunto: ${action.draft.subject}\n\n${action.draft.body}`,
        draft: action.draft,
      }) : ({
        label: "Acción",
        text: action.error ? `No se ha podido completar: ${JSON.stringify(action.error)}` : `${action.action} (n.º ${action.id}).`,
      }));
      if (!response.ok) {
        messages.push(...actions);
        displayMessages();
        throw new Error(result.error || "No se ha podido completar la consulta.");
      }
      messages.push({label: "Tú", text: question}, ...actions, {label: "Asistente", text: result.answer});
      history = result.history; pending = null; input.value = ""; status.textContent = "";
      displayMessages(); save();
    } catch (error) {
      status.textContent = error instanceof Error ? error.message : "No se ha podido completar la consulta.";
      save();
    } finally {
      busy = false; submit.disabled = false; matter.disabled = false;
      displayMessages();
    }
  });
})();
