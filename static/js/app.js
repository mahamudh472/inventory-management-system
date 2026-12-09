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

  // Print buttons (memos, reports).
  document.querySelectorAll("[data-print]").forEach((button) => {
    button.addEventListener("click", () => window.print());
  });

  // Sales memo builder: type-ahead product search, live totals and rows.
  const memoForm = document.getElementById("memoForm");
  if (memoForm) {
    const itemsBody = document.getElementById("memoItemsBody");
    const emptyRow = document.getElementById("memoEmptyRow");
    const totalForms = memoForm.querySelector('input[name="items-TOTAL_FORMS"]');
    const productMapElement = document.getElementById("memo-product-map");
    const products = productMapElement
      ? JSON.parse(productMapElement.textContent)
      : {};
    const lineCountElement = document.getElementById("memoLineCount");
    const totalElement = document.getElementById("memoTotal");
    const currency = new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: "USD",
    });

    if (!itemsBody || !emptyRow) return;

    const productEntries = Object.entries(products).map(([id, product]) => ({
      id,
      ...product,
    }));
    const rowState = new WeakMap();
    let comboCounter = 0;

    const rows = () => Array.from(itemsBody.querySelectorAll("tr.memo-item-row"));
    const isDeleted = (row) => {
      const input = row.querySelector('input[name$="-DELETE"]');
      return Boolean(input && input.checked);
    };
    const parseValue = (input) => {
      const value = parseFloat(input ? input.value : "");
      return Number.isFinite(value) ? value : 0;
    };
    const labelFor = (product) => `${product.name} · ${product.sku}`;
    const visibleRows = () => rows().filter((row) => !isDeleted(row));

    function measureText(state, product) {
      const select = state.measure;
      const option = select && select.options[select.selectedIndex];
      return (option && option.text) || product.measure_label;
    }

    function updateRow(row) {
      const state = rowState.get(row);
      if (!state) return;
      if (isDeleted(row)) {
        row.classList.add("is-removed");
        return;
      }
      const product = state.select.value
        ? products[state.select.value]
        : null;
      if (state.unitHint) {
        state.unitHint.textContent = product
          ? `${product.unit} · ${measureText(state, product)}`
          : "";
      }
      if (!state.lineTotal) return;
      state.lineTotal.textContent = product
        ? currency.format(
            parseValue(state.quantity) * parseValue(state.price)
          )
        : "—";
    }

    function recalc() {
      let lines = 0;
      let total = 0;
      visibleRows().forEach((row) => {
        const state = rowState.get(row);
        if (!state || !state.select.value) return;
        lines += 1;
        total +=
          parseValue(state.quantity) * parseValue(state.price);
      });
      if (lineCountElement) lineCountElement.textContent = String(lines);
      if (totalElement) totalElement.textContent = currency.format(total);
    }

    function clearProductError(row) {
      const error = row.querySelector("[data-product-error]");
      if (error) {
        error.textContent = "";
        error.classList.add("d-none");
      }
    }

    function showProductError(row, message) {
      const error = row.querySelector("[data-product-error]");
      if (!error) return;
      error.textContent = message;
      error.classList.remove("d-none");
    }

    function closeMenu(row) {
      const state = rowState.get(row);
      if (!state) return;
      state.menu.classList.remove("is-open");
      state.search.setAttribute("aria-expanded", "false");
      state.activeIndex = -1;
      state.matches = [];
    }

    function createOption(entry, active, row) {
      const option = document.createElement("div");
      option.className =
        "memo-product-option" + (active ? " is-active" : "");
      option.setAttribute("role", "option");
      option.dataset.productId = entry.id;

      const name = document.createElement("span");
      name.className = "memo-option-name";
      name.textContent = entry.name;

      const meta = document.createElement("span");
      meta.className = "memo-option-meta";
      meta.textContent = `${entry.sku} · ${entry.measure_label}`;

      option.append(name, meta);
      option.addEventListener("mousedown", (event) => {
        event.preventDefault();
        selectProduct(row, entry);
      });
      return option;
    }

    function renderMenu(row) {
      const state = rowState.get(row);
      if (!state) return;
      const query = state.search.value.trim().toLowerCase();
      const used = new Set(
        visibleRows()
          .filter((other) => other !== row)
          .map((other) => {
            const select = other.querySelector('select[name$="-product"]');
            return select ? select.value : "";
          })
          .filter(Boolean)
      );

      const matches = productEntries
        .filter((entry) => !used.has(entry.id))
        .filter(
          (entry) =>
            !query ||
            entry.name.toLowerCase().includes(query) ||
            entry.sku.toLowerCase().includes(query)
        )
        .slice(0, 8);

      state.matches = matches;
      state.activeIndex = matches.length ? 0 : -1;
      state.menu.replaceChildren();

      if (!matches.length) {
        const empty = document.createElement("div");
        empty.className = "memo-product-empty";
        empty.textContent = query
          ? "No products match that name."
          : "No products available.";
        state.menu.append(empty);
      } else {
        matches.forEach((entry, index) => {
          state.menu.append(createOption(entry, index === 0, row));
        });
      }

      state.menu.classList.add("is-open");
      state.search.setAttribute("aria-expanded", "true");
    }

    function highlight(row, index) {
      const state = rowState.get(row);
      if (!state) return;
      const options = Array.from(
        state.menu.querySelectorAll(".memo-product-option")
      );
      options.forEach((option, optionIndex) => {
        option.classList.toggle("is-active", optionIndex === index);
      });
      state.activeIndex = index;
    }

    function moveActive(row, step) {
      const state = rowState.get(row);
      if (!state || !state.matches.length) return;
      if (!state.menu.classList.contains("is-open")) {
        renderMenu(row);
        return;
      }
      const next =
        (state.activeIndex + step + state.matches.length) %
        state.matches.length;
      highlight(row, next);
    }

    function selectProduct(row, entry) {
      const state = rowState.get(row);
      if (!state || !entry) return;
      const previous = state.select.value;
      state.select.value = entry.id;
      state.search.value = labelFor(entry);

      if (previous !== entry.id) {
        if (state.price) state.price.value = entry.price;
        if (state.quantity && !state.quantity.value) {
          state.quantity.value = "1";
        }
        if (state.measure) state.measure.value = entry.measure_type;
      }

      clearProductError(row);
      closeMenu(row);
      updateRow(row);
      recalc();
    }

    function enhanceRow(row) {
      const state = {
        select: row.querySelector('select[name$="-product"]'),
        search: row.querySelector("[data-product-search]"),
        menu: row.querySelector("[data-product-menu]"),
        measure: row.querySelector('select[name$="-measure_type"]'),
        quantity: row.querySelector('input[name$="-quantity"]'),
        price: row.querySelector('input[name$="-unit_price"]'),
        lineTotal: row.querySelector("[data-line-total]"),
        unitHint: row.querySelector("[data-unit-hint]"),
        matches: [],
        activeIndex: -1,
      };
      if (!state.select || !state.search || !state.menu) return;
      rowState.set(row, state);

      comboCounter += 1;
      state.menu.id = `memo-product-menu-${comboCounter}`;
      state.search.setAttribute("aria-controls", state.menu.id);

      if (state.select.value && products[state.select.value]) {
        state.search.value = labelFor(products[state.select.value]);
      }

      state.search.addEventListener("focus", () => renderMenu(row));
      state.search.addEventListener("input", () => {
        const product = state.select.value
          ? products[state.select.value]
          : null;
        if (
          product &&
          state.search.value.trim() !== labelFor(product)
        ) {
          state.select.value = "";
        }
        clearProductError(row);
        updateRow(row);
        recalc();
        renderMenu(row);
      });

      state.search.addEventListener("keydown", (event) => {
        if (event.key === "ArrowDown") {
          event.preventDefault();
          if (!state.menu.classList.contains("is-open")) {
            renderMenu(row);
          } else {
            moveActive(row, 1);
          }
        } else if (event.key === "ArrowUp") {
          event.preventDefault();
          if (!state.menu.classList.contains("is-open")) {
            renderMenu(row);
          } else {
            moveActive(row, -1);
          }
        } else if (event.key === "Enter") {
          if (
            state.menu.classList.contains("is-open") &&
            state.activeIndex >= 0 &&
            state.matches[state.activeIndex]
          ) {
            event.preventDefault();
            selectProduct(row, state.matches[state.activeIndex]);
          }
        } else if (event.key === "Escape") {
          closeMenu(row);
        }
      });

      state.search.addEventListener("blur", () => {
        window.setTimeout(() => closeMenu(row), 120);
      });

      if (state.measure) {
        state.measure.addEventListener("change", () => updateRow(row));
      }
      if (state.quantity) {
        state.quantity.addEventListener("input", () => {
          updateRow(row);
          recalc();
        });
      }
      if (state.price) {
        state.price.addEventListener("input", () => {
          updateRow(row);
          recalc();
        });
      }

      updateRow(row);
    }

    function addRow() {
      if (!totalForms) return;
      const index = parseInt(totalForms.value, 10) || 0;
      const markup = emptyRow.innerHTML.replace(/__prefix__/g, String(index));
      const wrapper = document.createElement("tbody");
      wrapper.innerHTML = markup.trim();
      const row = wrapper.querySelector("tr.memo-item-row");
      if (!row) return;
      itemsBody.appendChild(row);
      totalForms.value = String(index + 1);
      enhanceRow(row);
      recalc();
      const search = row.querySelector("[data-product-search]");
      if (search) search.focus();
    }

    memoForm.addEventListener("click", (event) => {
      const addButton = event.target.closest("[data-memo-add]");
      if (addButton) {
        event.preventDefault();
        addRow();
        return;
      }

      const removeButton = event.target.closest("[data-memo-remove]");
      if (removeButton) {
        event.preventDefault();
        const row = removeButton.closest("tr.memo-item-row");
        if (!row) return;
        const deleteInput = row.querySelector('input[name$="-DELETE"]');
        if (deleteInput) deleteInput.checked = true;
        closeMenu(row);
        row.classList.add("is-removed");
        recalc();
      }
    });

    memoForm.addEventListener("submit", (event) => {
      let invalid = false;
      visibleRows().forEach((row) => {
        const state = rowState.get(row);
        if (!state) return;
        const text = state.search.value.trim();
        if (text && !state.select.value) {
          invalid = true;
          showProductError(
            row,
            "Choose a product from the suggestions."
          );
        }
      });
      if (invalid) {
        event.preventDefault();
        event.stopImmediatePropagation();
        const firstError = memoForm.querySelector(
          "[data-product-error]:not(.d-none)"
        );
        if (firstError) firstError.scrollIntoView({ block: "center" });
      }
    });

    rows().forEach(enhanceRow);
    recalc();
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
