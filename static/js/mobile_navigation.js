const navigationToggle = document.querySelector(".navigation-toggle");
const navigationClose = document.querySelector(".navigation-close");
const navigationBackdrop = document.querySelector(".navigation-backdrop");
const sidebar = document.querySelector("#sidebar");

if (navigationToggle && navigationClose && navigationBackdrop && sidebar) {
  const mobileViewport = window.matchMedia("(max-width: 760px)");

  function closeNavigation(restoreFocus = true) {
    document.body.classList.remove("navigation-open");
    navigationToggle.setAttribute("aria-expanded", "false");
    if (restoreFocus && mobileViewport.matches) navigationToggle.focus();
  }

  navigationToggle.addEventListener("click", () => {
    document.body.classList.add("navigation-open");
    navigationToggle.setAttribute("aria-expanded", "true");
    navigationClose.focus();
  });
  navigationClose.addEventListener("click", () => closeNavigation());
  navigationBackdrop.addEventListener("click", () => closeNavigation());
  mobileViewport.addEventListener("change", () => closeNavigation(false));
  document.addEventListener("keydown", (event) => {
    if (!document.body.classList.contains("navigation-open")) return;
    if (event.key === "Escape") {
      closeNavigation();
    } else if (event.key === "Tab") {
      const focusable = Array.from(sidebar.querySelectorAll("a[href], button:not([disabled])"));
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
  });

  document.body.classList.add("navigation-ready");
}
