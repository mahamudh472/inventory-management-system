(function () {
  "use strict";

  const body = document.body;
  const openSidebar = () => body.classList.add("sidebar-open");
  const closeSidebar = () => body.classList.remove("sidebar-open");

  document.querySelectorAll("[data-sidebar-open]").forEach((button) => {
    button.addEventListener("click", openSidebar);
  });
  document.querySelectorAll("[data-sidebar-close]").forEach((button) => {
    button.addEventListener("click", closeSidebar);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeSidebar();
  });

  // Confirmation prompts for destructive actions.
  document.querySelectorAll("[data-confirm]").forEach((element) => {
    const message = element.getAttribute("data-confirm");
    const eventName = element.tagName === "FORM" ? "submit" : "click";
    element.addEventListener(eventName, (event) => {
      if (!window.confirm(message)) event.preventDefault();
    });
  });

  // Bootstrap tooltips.
  document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach((element) => {
    new bootstrap.Tooltip(element);
  });

  // Contextual help for the stock movement form.
  const movementType = document.getElementById("id_movement_type");
  const movementHint = document.getElementById("movementHint");
  const quantityLabel = document.getElementById("quantityLabel");
  const quantityHelp = document.getElementById("quantityHelp");

  const hints = {
    IN: {
      label: "Quantity received",
      help: "Units added to the selected warehouse.",
      hint: "Stock in adds the quantity to the warehouse balance.",
      className: "",
    },
    OUT: {
      label: "Quantity shipped",
      help: "Cannot exceed the quantity currently on hand.",
      hint: "Stock out subtracts from the warehouse and is rejected if stock is insufficient.",
      className: "out",
    },
    ADJ: {
      label: "Counted quantity",
      help: "Set this to the physical count. It replaces the current balance for this warehouse.",
      hint: "An adjustment sets the on-hand balance to the counted value and records the difference.",
      className: "adjust",
    },
  };

  function syncMovementHint() {
    if (!movementType) return;
    const config = hints[movementType.value] || hints.IN;
    if (quantityLabel) quantityLabel.textContent = config.label;
    if (quantityHelp) quantityHelp.textContent = config.help;
    if (movementHint) {
      movementHint.textContent = config.hint;
      movementHint.classList.remove("out", "adjust");
      if (config.className) movementHint.classList.add(config.className);
    }
  }

  if (movementType) {
    movementType.addEventListener("change", syncMovementHint);
    syncMovementHint();
  }

  // Prevent double submissions on forms that opt in.
  document.querySelectorAll("form[data-submit-once]").forEach((form) => {
    form.addEventListener("submit", () => {
      const button = form.querySelector('button[type="submit"]');
      if (button && !button.disabled) {
        window.setTimeout(() => {
          button.disabled = true;
          button.innerHTML =
            '<span class="spinner-border spinner-border-sm me-2"></span>Saving…';
        }, 0);
      }
    });
  });
})();
