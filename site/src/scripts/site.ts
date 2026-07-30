type FeeClassification = "legitimate" | "negotiable" | "red_flag";
type FeeLineType =
  | "doc"
  | "addon"
  | "tax"
  | "registration"
  | "rebate"
  | "finance_condition"
  | "other";

interface LineItem {
  name: string;
  amount: number;
  feeLineType: FeeLineType;
  flag: "none" | "negotiable" | "red_flag";
  reason: string;
}

interface Worksheet {
  id: string;
  label: string;
  dealerName: string;
  tacticSummary: string;
  vehicle: string;
  fictional: true;
  advertisedPrice: number;
  discounts: LineItem[];
  addOns: LineItem[];
  dealerFees: LineItem[];
  taxes: number;
  titleRegistration: number;
  rebates: LineItem[];
  tradeAssumptions: {
    allowance: number;
    payoff: number;
    netEquity: number;
    note: string;
  };
  financingAssumptions: {
    cashDown: number;
    amountFinanced: number;
    aprPercent: number;
    termMonths: number;
    monthlyPayment: number;
  };
  totalOfPayments: number;
  totalPaidOverLoanLife: number;
  financeCharge: number;
  outTheDoorPrice: number;
  dealerControlledSubtotal: number;
  questionsToAsk: string[];
  clarificationMessage: string;
}

interface FeeEntry {
  name: string;
  aliases: string[];
  feeLineType: FeeLineType;
  classification: FeeClassification;
  explanation: string;
  askThis: string;
}

const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

function parseJson<T>(id: string): T[] {
  const node = document.getElementById(id);
  if (!node?.textContent) return [];
  try {
    return JSON.parse(node.textContent) as T[];
  } catch {
    return [];
  }
}

function escapeHtml(value: string): string {
  return value.replace(
    /[&<>"']/g,
    (character) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;",
      })[character] ?? character,
  );
}

function initMobileMenu(): void {
  document.querySelectorAll<HTMLAnchorElement>(".mobile-nav a").forEach((link) => {
    link.addEventListener("click", () => {
      link.closest<HTMLDetailsElement>("details")?.removeAttribute("open");
    });
  });
}

function applyReachableState(): void {
  const state = new URLSearchParams(window.location.search).get("state");
  if (!state || !["loading", "empty", "error", "success", "disabled"].includes(state)) {
    return;
  }

  document.querySelectorAll<HTMLElement>("[data-stateful]").forEach((component) => {
    const label = component.dataset.stateful || "Component";
    if (state === "loading") {
      component.innerHTML = `<div class="state-panel" role="status"><p><strong>${escapeHtml(label)} loading</strong></p><div class="skeleton" aria-hidden="true"></div></div>`;
      return;
    }
    if (state === "empty") {
      component.innerHTML = `<div class="state-panel"><h2>${escapeHtml(label)} is empty</h2><p>Choose an example or enter a value to continue.</p></div>`;
      return;
    }
    if (state === "error") {
      component.innerHTML = `<div class="error-panel" role="alert"><h2>We could not load ${escapeHtml(label.toLowerCase())}</h2><p>Refresh the page to try again. Nothing was submitted or changed.</p></div>`;
      return;
    }
    if (state === "disabled") {
      component.querySelectorAll<HTMLElement>("button, input, select").forEach((control) => {
        control.setAttribute("aria-disabled", "true");
        control.setAttribute("title", "This demonstration control is disabled.");
        if (
          control instanceof HTMLButtonElement ||
          control instanceof HTMLInputElement ||
          control instanceof HTMLSelectElement
        ) {
          control.disabled = true;
        }
      });
      component.insertAdjacentHTML(
        "afterbegin",
        `<div class="state-panel" role="status"><strong>${escapeHtml(label)} disabled.</strong> This state is available for accessibility review.</div>`,
      );
      return;
    }
    component.insertAdjacentHTML(
      "afterbegin",
      `<div class="success-panel" role="status"><strong>${escapeHtml(label)} ready.</strong> The demonstration loaded successfully.</div>`,
    );
  });
}

function initTeardown(): void {
  const root = document.querySelector<HTMLElement>("[data-teardown]");
  if (!root) return;
  const worksheets = parseJson<Worksheet>("worksheets-data");
  if (worksheets.length === 0) return;

  const tabs = Array.from(root.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
  const panel = root.querySelector<HTMLElement>('[role="tabpanel"]');
  const summary = root.querySelector<HTMLElement>("[data-teardown-summary]");
  const groups = root.querySelector<HTMLElement>("[data-line-groups]");
  const message = root.querySelector<HTMLElement>("[data-message-text]");
  const questions = root.querySelector<HTMLElement>("[data-questions]");
  const flaggedToggle = root.querySelector<HTMLButtonElement>("[data-flagged-toggle]");
  const flaggedCount = root.querySelector<HTMLElement>("[data-flagged-count]");
  const expandToggle = root.querySelector<HTMLButtonElement>("[data-expand-all]");
  const copyButton = root.querySelector<HTMLButtonElement>("[data-copy-message]");
  const copyStatus = root.querySelector<HTMLElement>("[data-copy-status]");
  const compareButton = root.querySelector<HTMLButtonElement>("[data-open-comparison]");
  const dialog = document.querySelector<HTMLDialogElement>("[data-comparison-dialog]");
  const tableBody = dialog?.querySelector<HTMLTableSectionElement>("tbody");
  const mobileComparison = dialog?.querySelector<HTMLElement>("[data-comparison-mobile]");
  const closeDialog = dialog?.querySelector<HTMLButtonElement>("[data-close-dialog]");
  if (!panel || !summary || !groups || !message || !questions) return;

  let selectedId =
    new URLSearchParams(window.location.search).get("w")?.toLowerCase() || "a";
  if (!worksheets.some((worksheet) => worksheet.id === selectedId)) selectedId = "a";
  let flaggedOnly = false;
  let sortColumn: keyof Worksheet | "monthlyPayment" | "termMonths" = "outTheDoorPrice";
  let sortDirection: "ascending" | "descending" = "ascending";

  const groupDefinitions = (worksheet: Worksheet) => [
    {
      id: "advertised",
      label: "Advertised price",
      items: [
        {
          name: "Advertised vehicle price",
          amount: worksheet.advertisedPrice,
          feeLineType: "other" as FeeLineType,
          flag: "none" as const,
          reason: "The starting written vehicle price.",
        },
      ],
    },
    { id: "discounts", label: "Discounts", items: worksheet.discounts },
    { id: "addons", label: "Add-ons", items: worksheet.addOns },
    { id: "fees", label: "Dealer fees", items: worksheet.dealerFees },
    {
      id: "tax-government",
      label: "Taxes and government",
      items: [
        {
          name: "Estimated taxes",
          amount: worksheet.taxes,
          feeLineType: "tax" as FeeLineType,
          flag: "none" as const,
          reason: "Estimated government tax amount.",
        },
        {
          name: "Title and registration",
          amount: worksheet.titleRegistration,
          feeLineType: "registration" as FeeLineType,
          flag: "none" as const,
          reason: "Estimated title and registration amount.",
        },
        ...worksheet.rebates,
      ],
    },
    {
      id: "trade-financing",
      label: "Trade and financing",
      items: [
        {
          name: "Cash down",
          amount: worksheet.financingAssumptions.cashDown,
          feeLineType: "other" as FeeLineType,
          flag: "none" as const,
          reason: worksheet.tradeAssumptions.note,
        },
        {
          name: "Amount financed",
          amount: worksheet.financingAssumptions.amountFinanced,
          feeLineType: "finance_condition" as FeeLineType,
          flag: "none" as const,
          reason: `${worksheet.financingAssumptions.aprPercent}% APR for ${worksheet.financingAssumptions.termMonths} months.`,
        },
        {
          name: "Total paid over loan life",
          amount: worksheet.totalPaidOverLoanLife,
          feeLineType: "finance_condition" as FeeLineType,
          flag: "none" as const,
          reason: `Includes ${money.format(worksheet.financeCharge)} in estimated finance charges.`,
        },
      ],
    },
  ];

  const renderGroups = (worksheet: Worksheet): void => {
    const definitions = groupDefinitions(worksheet);
    groups.innerHTML = definitions
      .map((group) => {
        const visibleItems = flaggedOnly
          ? group.items.filter((item) => item.flag !== "none")
          : group.items;
        if (flaggedOnly && visibleItems.length === 0) return "";
        const subtotal = group.items.reduce((total, item) => total + item.amount, 0);
        return `<section class="line-group" data-group="${group.id}">
          <button type="button" aria-expanded="false" aria-controls="group-${group.id}">
            <strong>${escapeHtml(group.label)}</strong>
            <span class="small muted">${group.items.length} ${group.items.length === 1 ? "line" : "lines"}</span>
            <span class="mono-num">${money.format(subtotal)}</span>
          </button>
          <div class="group-items" id="group-${group.id}" hidden>
            ${
              visibleItems.length
                ? visibleItems
                    .map(
                      (item) => `<div class="line-item ${item.flag}">
                        <div>
                          <strong>${escapeHtml(item.name)}</strong>
                          ${
                            item.flag === "red_flag"
                              ? '<span class="badge badge-danger">⚑ Red flag</span>'
                              : item.flag === "negotiable"
                                ? '<span class="badge badge-warning">◇ Negotiable</span>'
                                : ""
                          }
                        </div>
                        <span class="mono-num">${money.format(item.amount)}</span>
                        <p>${escapeHtml(item.reason)}</p>
                      </div>`,
                    )
                    .join("")
                : '<p class="small muted">No lines in this group.</p>'
            }
          </div>
        </section>`;
      })
      .join("");

    if (flaggedOnly && groups.childElementCount === 0) {
      groups.innerHTML =
        '<div class="state-panel">No red-flag lines on this worksheet — this is the contrast case.</div>';
    }

    groups.querySelectorAll<HTMLButtonElement>(".line-group > button").forEach((button) => {
      button.addEventListener("click", () => toggleGroup(button));
      button.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && button.getAttribute("aria-expanded") === "true") {
          setGroupExpanded(button, false);
        }
      });
    });
  };

  const setGroupExpanded = (button: HTMLButtonElement, expanded: boolean): void => {
    const content = document.getElementById(button.getAttribute("aria-controls") || "");
    button.setAttribute("aria-expanded", String(expanded));
    if (content) content.hidden = !expanded;
  };

  const toggleGroup = (button: HTMLButtonElement): void => {
    const nextExpanded = button.getAttribute("aria-expanded") !== "true";
    if (nextExpanded && window.matchMedia("(max-width: 767px)").matches) {
      groups.querySelectorAll<HTMLButtonElement>(".line-group > button").forEach((other) => {
        if (other !== button) setGroupExpanded(other, false);
      });
    }
    setGroupExpanded(button, nextExpanded);
    if (nextExpanded && window.matchMedia("(max-width: 767px)").matches) {
      window.requestAnimationFrame(() =>
        button.scrollIntoView({ behavior: "smooth", block: "start" }),
      );
    }
  };

  const renderWorksheet = (): void => {
    const worksheet = worksheets.find((candidate) => candidate.id === selectedId) ?? worksheets[0];
    if (!worksheet) return;
    tabs.forEach((tab) => {
      const selected = tab.dataset.worksheetId === worksheet.id;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
    });
    panel.setAttribute("aria-labelledby", `worksheet-tab-${worksheet.id}`);
    summary.innerHTML = `
      <div class="summary-tile"><span>Advertised</span><strong class="mono-num">${money.format(worksheet.advertisedPrice)}</strong></div>
      <div class="summary-tile"><span>Dealer-controlled</span><strong class="mono-num">${money.format(worksheet.dealerControlledSubtotal)}</strong></div>
      <div class="summary-tile"><span>Out the door</span><strong class="mono-num">${money.format(worksheet.outTheDoorPrice)}</strong></div>
      <div class="summary-tile"><span>Total paid</span><strong class="mono-num">${money.format(worksheet.totalPaidOverLoanLife)}</strong></div>`;
    renderGroups(worksheet);
    message.textContent = worksheet.clarificationMessage;
    questions.innerHTML = worksheet.questionsToAsk
      .map((question) => `<li>${escapeHtml(question)}</li>`)
      .join("");
    const flaggedItems = [
      ...worksheet.discounts,
      ...worksheet.addOns,
      ...worksheet.dealerFees,
      ...worksheet.rebates,
    ].filter((item) => item.flag !== "none").length;
    if (flaggedCount) flaggedCount.textContent = `(${flaggedItems})`;
    const query = new URLSearchParams(window.location.search);
    query.set("w", worksheet.id);
    query.delete("state");
    history.replaceState(null, "", `${window.location.pathname}?${query.toString()}`);
  };

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => {
      selectedId = tab.dataset.worksheetId || "a";
      renderWorksheet();
    });
    tab.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      let nextIndex = index;
      if (event.key === "ArrowLeft") nextIndex = (index - 1 + tabs.length) % tabs.length;
      if (event.key === "ArrowRight") nextIndex = (index + 1) % tabs.length;
      if (event.key === "Home") nextIndex = 0;
      if (event.key === "End") nextIndex = tabs.length - 1;
      const nextTab = tabs[nextIndex];
      if (nextTab) {
        selectedId = nextTab.dataset.worksheetId || "a";
        nextTab.focus();
        renderWorksheet();
      }
    });
  });

  flaggedToggle?.addEventListener("click", () => {
    flaggedOnly = !flaggedOnly;
    flaggedToggle.setAttribute("aria-pressed", String(flaggedOnly));
    const countText = flaggedCount?.textContent || "";
    flaggedToggle.firstChild!.textContent = flaggedOnly ? "Show all lines " : "Show flagged only ";
    if (flaggedCount) flaggedCount.textContent = countText;
    renderWorksheet();
  });

  expandToggle?.addEventListener("click", () => {
    const buttons = Array.from(groups.querySelectorAll<HTMLButtonElement>(".line-group > button"));
    const shouldExpand = buttons.some(
      (button) => button.getAttribute("aria-expanded") !== "true",
    );
    buttons.forEach((button) => setGroupExpanded(button, shouldExpand));
    expandToggle.textContent = shouldExpand ? "Collapse all" : "Expand all";
  });

  const copyMessage = async (): Promise<void> => {
    const text = message.textContent || "";
    try {
      await navigator.clipboard.writeText(text);
      if (copyStatus) copyStatus.textContent = "Copied";
      window.setTimeout(() => {
        if (copyStatus) copyStatus.textContent = "";
      }, 2_000);
    } catch {
      const textarea = document.createElement("textarea");
      textarea.value = text;
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      document.body.append(textarea);
      textarea.select();
      const copied = document.execCommand("copy");
      if (!copied) {
        textarea.style.position = "static";
        textarea.style.opacity = "1";
        textarea.style.width = "100%";
        message.after(textarea);
        textarea.focus();
        textarea.select();
        if (copyStatus) copyStatus.textContent = "Copy failed — select the text and copy manually";
      } else if (copyStatus) {
        copyStatus.textContent = "Copied";
        textarea.remove();
      }
    }
  };

  copyButton?.addEventListener("click", () => void copyMessage());

  const readSortValue = (worksheet: Worksheet): number => {
    if (sortColumn === "monthlyPayment") return worksheet.financingAssumptions.monthlyPayment;
    if (sortColumn === "termMonths") return worksheet.financingAssumptions.termMonths;
    const value = worksheet[sortColumn];
    return typeof value === "number" ? value : 0;
  };

  const renderComparison = (): void => {
    if (!tableBody || !mobileComparison) return;
    const sorted = [...worksheets].sort((left, right) => {
      const delta = readSortValue(left) - readSortValue(right);
      return sortDirection === "ascending" ? delta : -delta;
    });
    const lowestOtd = Math.min(...worksheets.map((item) => item.outTheDoorPrice));
    const lowestPaid = Math.min(...worksheets.map((item) => item.totalPaidOverLoanLife));
    const highestPaid = Math.max(...worksheets.map((item) => item.totalPaidOverLoanLife));
    tableBody.innerHTML = sorted
      .map(
        (worksheet) => `<tr>
          <th scope="row">${escapeHtml(worksheet.dealerName)}</th>
          <td>${money.format(worksheet.advertisedPrice)}</td>
          <td>${money.format(worksheet.dealerControlledSubtotal)}</td>
          <td class="${worksheet.outTheDoorPrice === lowestOtd ? "lowest" : ""}">${money.format(worksheet.outTheDoorPrice)} ${worksheet.outTheDoorPrice === lowestOtd ? '<span class="badge badge-success">Lowest</span>' : ""}</td>
          <td>${money.format(worksheet.financingAssumptions.monthlyPayment)}</td>
          <td>${worksheet.financingAssumptions.termMonths} mo.</td>
          <td class="${worksheet.totalPaidOverLoanLife === lowestPaid ? "lowest" : worksheet.totalPaidOverLoanLife === highestPaid ? "highest" : ""}">${money.format(worksheet.totalPaidOverLoanLife)} ${worksheet.totalPaidOverLoanLife === lowestPaid ? '<span class="badge badge-success">Lowest</span>' : worksheet.totalPaidOverLoanLife === highestPaid ? '<span class="badge badge-danger">Highest</span>' : ""}</td>
        </tr>`,
      )
      .join("");
    mobileComparison.innerHTML = sorted
      .map(
        (worksheet) => `<article class="comparison-card card">
          <h2>${escapeHtml(worksheet.dealerName)}</h2>
          <dl>
            <dt>Advertised</dt><dd>${money.format(worksheet.advertisedPrice)}</dd>
            <dt>Dealer-controlled</dt><dd>${money.format(worksheet.dealerControlledSubtotal)}</dd>
            <dt>OTD</dt><dd>${money.format(worksheet.outTheDoorPrice)}</dd>
            <dt>Monthly</dt><dd>${money.format(worksheet.financingAssumptions.monthlyPayment)}</dd>
            <dt>Term</dt><dd>${worksheet.financingAssumptions.termMonths} months</dd>
            <dt>Total paid</dt><dd>${money.format(worksheet.totalPaidOverLoanLife)}</dd>
          </dl>
        </article>`,
      )
      .join("");
    dialog
      ?.querySelectorAll<HTMLButtonElement>("th button[data-sort]")
      .forEach((button) => {
        const active = button.dataset.sort === sortColumn;
        button.closest("th")?.setAttribute(
          "aria-sort",
          active ? sortDirection : "none",
        );
      });
  };

  dialog?.querySelectorAll<HTMLButtonElement>("th button[data-sort]").forEach((button) => {
    button.addEventListener("click", () => {
      const column = button.dataset.sort as typeof sortColumn;
      if (column === sortColumn) {
        sortDirection = sortDirection === "ascending" ? "descending" : "ascending";
      } else {
        sortColumn = column;
        sortDirection = "ascending";
      }
      renderComparison();
    });
  });

  compareButton?.addEventListener("click", () => {
    renderComparison();
    dialog?.showModal();
  });
  closeDialog?.addEventListener("click", () => dialog?.close());
  dialog?.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });

  renderWorksheet();
}

function initCalculator(): void {
  const form = document.querySelector<HTMLFormElement>("[data-calculator]");
  if (!form) return;
  const defaults: Record<string, number> = {
    salePrice: 38_740,
    dealerAddons: 1_294,
    docFee: 699,
    taxesEstimate: 2_130,
    titleRegistrationEstimate: 391,
    rebatesIncentives: 750,
    otherFees: 0,
  };
  const output = document.querySelector<HTMLElement>("[data-estimated-otd]");
  const controlled = document.querySelector<HTMLElement>("[data-dealer-controlled]");
  const rebates = document.querySelector<HTMLElement>("[data-rebates]");
  const status = document.querySelector<HTMLElement>("[data-calculator-status]");

  const calculate = (): void => {
    const values: Record<string, number> = {};
    form.querySelectorAll<HTMLInputElement>("input[data-calc-key]").forEach((input) => {
      const key = input.dataset.calcKey || "";
      const number = Number(input.value);
      const hint = document.getElementById(`${input.id}-hint`);
      if (!Number.isFinite(number)) {
        values[key] = 0;
        if (hint) hint.textContent = "Enter a number";
      } else {
        values[key] = Math.max(number, 0);
        if (hint) hint.textContent = input.dataset.helper || "";
      }
    });
    const dealerControlled =
      (values.dealerAddons || 0) + (values.docFee || 0) + (values.otherFees || 0);
    const estimated =
      (values.salePrice || 0) +
      dealerControlled +
      (values.taxesEstimate || 0) +
      (values.titleRegistrationEstimate || 0) -
      (values.rebatesIncentives || 0);
    if (output) output.textContent = money.format(estimated);
    if (controlled) controlled.textContent = money.format(dealerControlled);
    if (rebates) rebates.textContent = money.format(values.rebatesIncentives || 0);
  };

  form.querySelectorAll<HTMLInputElement>("input[data-calc-key]").forEach((input) => {
    input.addEventListener("input", calculate);
    input.addEventListener("change", () => {
      const value = Number(input.value);
      if (Number.isFinite(value) && value < 0) input.value = "0";
      calculate();
    });
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    calculate();
    if (status) status.textContent = "Estimate updated";
  });

  form.querySelector<HTMLButtonElement>("[data-calculator-reset]")?.addEventListener("click", () => {
    form.querySelectorAll<HTMLInputElement>("input[data-calc-key]").forEach((input) => {
      const key = input.dataset.calcKey || "";
      input.value = String(defaults[key] ?? 0);
    });
    calculate();
    if (status) status.textContent = "Example values restored";
  });

  calculate();
}

function initFeeChecker(): void {
  const root = document.querySelector<HTMLElement>("[data-fee-checker]");
  if (!root) return;
  const fees = parseJson<FeeEntry>("fees-data");
  const input = root.querySelector<HTMLInputElement>("[data-fee-search]");
  const tableBody = root.querySelector<HTMLTableSectionElement>("tbody");
  const mobile = root.querySelector<HTMLElement>("[data-fee-mobile]");
  const status = root.querySelector<HTMLElement>("[data-fee-count]");
  const noResults = root.querySelector<HTMLElement>("[data-fee-no-results]");
  const noResultsCopy = root.querySelector<HTMLElement>("[data-fee-no-results-copy]");
  if (!input || !tableBody || !mobile || !status || !noResults) return;
  const order: Record<FeeClassification, number> = {
    red_flag: 0,
    negotiable: 1,
    legitimate: 2,
  };
  const label: Record<FeeClassification, string> = {
    red_flag: "Red flag",
    negotiable: "Negotiable",
    legitimate: "Legitimate",
  };
  const icon: Record<FeeClassification, string> = {
    red_flag: "⚑",
    negotiable: "◇",
    legitimate: "✓",
  };
  let debounce: number | undefined;

  const render = (): void => {
    const query = input.value.trim().toLowerCase();
    const filtered = fees
      .filter((fee) =>
        [fee.name, ...fee.aliases].some((value) => value.toLowerCase().includes(query)),
      )
      .sort(
        (left, right) =>
          order[left.classification] - order[right.classification] ||
          left.name.localeCompare(right.name),
      );
    status.textContent = `Showing ${filtered.length} of ${fees.length}`;
    noResults.hidden = filtered.length !== 0;
    if (noResultsCopy && filtered.length === 0) {
      noResultsCopy.textContent = `No match for '${input.value.trim()}'. Try 'doc fee', 'protection', or 'market adjustment'.`;
    }
    tableBody.innerHTML = filtered
      .map(
        (fee) => `<tr>
          <th scope="row">${escapeHtml(fee.name)}</th>
          <td><span class="badge ${fee.classification === "red_flag" ? "badge-danger" : fee.classification === "negotiable" ? "badge-warning" : "badge-success"}">${icon[fee.classification]} ${label[fee.classification]}</span></td>
          <td>${escapeHtml(fee.feeLineType)}</td>
          <td>${escapeHtml(fee.explanation)}</td>
          <td>${escapeHtml(fee.askThis)}</td>
        </tr>`,
      )
      .join("");
    mobile.innerHTML = filtered
      .map(
        (fee) => `<article class="fee-card card">
          <h2>${escapeHtml(fee.name)}</h2>
          <p><span class="badge ${fee.classification === "red_flag" ? "badge-danger" : fee.classification === "negotiable" ? "badge-warning" : "badge-success"}">${icon[fee.classification]} ${label[fee.classification]}</span></p>
          <dl>
            <dt>Type</dt><dd>${escapeHtml(fee.feeLineType)}</dd>
            <dt>What it means</dt><dd>${escapeHtml(fee.explanation)}</dd>
            <dt>Ask this</dt><dd>${escapeHtml(fee.askThis)}</dd>
          </dl>
        </article>`,
      )
      .join("");
  };

  input.addEventListener("input", () => {
    window.clearTimeout(debounce);
    debounce = window.setTimeout(render, 150);
  });
  noResults.querySelectorAll<HTMLButtonElement>("[data-fee-chip]").forEach((chip) => {
    chip.addEventListener("click", () => {
      input.value = chip.dataset.feeChip || "";
      input.focus();
      render();
    });
  });
  render();
}

function initAccessForm(): void {
  const form = document.querySelector<HTMLFormElement>("[data-access-form]");
  if (!form) return;
  const submit = form.querySelector<HTMLButtonElement>('button[type="submit"]');
  const reason = document.querySelector<HTMLElement>("[data-submit-reason]");
  const success = document.querySelector<HTMLElement>("[data-access-success]");
  const storageError = document.querySelector<HTMLElement>("[data-access-error]");
  const successEmail = success?.querySelector<HTMLElement>("[data-success-email]");
  const consentLabel =
    "I agree to receive email about the OTDZEN launch. I can unsubscribe at any time.";
  let formStartedAt: number | null = null;

  const fieldRules: Record<string, (value: string) => string> = {
    firstName: (value) =>
      value.trim().length >= 1 && value.trim().length <= 40
        ? ""
        : "Enter a first name using 1–40 characters.",
    email: (value) =>
      value.length <= 254 && /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(value)
        ? ""
        : "Enter a valid email address.",
    zip: (value) => (/^\d{5}$/.test(value) ? "" : "Enter a five-digit ZIP code."),
    shoppingTimeframe: (value) => (value ? "" : "Choose a shopping timeframe."),
    referralSource: (value) => (value ? "" : "Choose how you heard about OTDZEN."),
    consent: (value) => (value === "true" ? "" : "Consent is required to join the list."),
  };

  const getValue = (field: HTMLInputElement | HTMLSelectElement): string =>
    field instanceof HTMLInputElement && field.type === "checkbox"
      ? String(field.checked)
      : field.value;

  const validateField = (
    field: HTMLInputElement | HTMLSelectElement,
    showError: boolean,
  ): boolean => {
    const rule = fieldRules[field.name];
    if (!rule) return true;
    const error = rule(getValue(field));
    const errorNode = document.getElementById(`${field.id}-error`);
    field.setAttribute("aria-invalid", String(Boolean(error)));
    if (errorNode && showError) errorNode.textContent = error;
    if (errorNode && !error) errorNode.textContent = "";
    return !error;
  };

  const validateAll = (showErrors: boolean): boolean => {
    const fields = Array.from(
      form.querySelectorAll<HTMLInputElement | HTMLSelectElement>(
        "input:not([name=company_website]), select",
      ),
    );
    const valid = fields.every((field) => validateField(field, showErrors));
    if (submit) {
      submit.disabled = !valid;
      submit.setAttribute("aria-disabled", String(!valid));
    }
    if (reason) reason.textContent = valid ? "Ready to request access" : "Complete all fields to continue";
    return valid;
  };

  form.addEventListener(
    "focusin",
    () => {
      const now = Date.now();
      if (formStartedAt === null || now - formStartedAt > 3_600_000) formStartedAt = now;
    },
    { once: false },
  );
  form.querySelectorAll<HTMLInputElement | HTMLSelectElement>("input, select").forEach((field) => {
    field.addEventListener("blur", () => {
      validateField(field, true);
      validateAll(false);
    });
    field.addEventListener("change", () => validateAll(false));
    field.addEventListener("input", () => validateAll(false));
  });

  const showSuccess = (email: string): void => {
    form.hidden = true;
    if (storageError) storageError.hidden = true;
    if (successEmail) successEmail.textContent = email;
    if (success) {
      success.hidden = false;
      success.focus();
    }
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!validateAll(true)) {
      form
        .querySelector<HTMLInputElement | HTMLSelectElement>('[aria-invalid="true"]')
        ?.focus();
      return;
    }
    const startedAt = formStartedAt ?? Date.now();
    const elapsed = Date.now() - startedAt;
    const emailField = form.elements.namedItem("email") as HTMLInputElement;
    const honeypot = form.elements.namedItem("company_website") as HTMLInputElement;
    if (honeypot.value.trim() || elapsed < 3_000) {
      showSuccess(emailField.value.trim().toLowerCase());
      return;
    }
    if (submit) {
      submit.disabled = true;
      submit.setAttribute("aria-disabled", "true");
      submit.textContent = "Saving request…";
    }
    if (storageError) storageError.hidden = true;
    const data = new FormData(form);
    const payload = {
      firstName: String(data.get("firstName") || "").trim(),
      email: String(data.get("email") || "").trim().toLowerCase(),
      zip: String(data.get("zip") || "").trim(),
      shoppingTimeframe: String(data.get("shoppingTimeframe") || ""),
      referralSource: String(data.get("referralSource") || ""),
      consentAcceptedAt: new Date().toISOString(),
      consentVersion: consentLabel,
      companyWebsite: String(data.get("company_website") || ""),
      formStartedAt: startedAt,
    };
    try {
      const response = await fetch("/api/founding-access", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) throw new Error("storage");
      showSuccess(payload.email);
    } catch {
      if (storageError) {
        storageError.hidden = false;
        storageError.focus();
      }
      if (submit) {
        submit.disabled = false;
        submit.setAttribute("aria-disabled", "false");
        submit.textContent = "Request founding access";
      }
    }
  });

  validateAll(false);
}

function initFaq(): void {
  const hash = window.location.hash;
  if (!hash) return;
  const item = document.querySelector<HTMLDetailsElement>(hash);
  if (item?.classList.contains("faq-item")) item.open = true;
}

initMobileMenu();
applyReachableState();
initTeardown();
initCalculator();
initFeeChecker();
initAccessForm();
initFaq();
