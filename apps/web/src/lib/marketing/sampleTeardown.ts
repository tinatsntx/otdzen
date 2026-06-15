export type SampleQuoteLine = {
  label: string;
  amount: number;
  note: string;
};

export type SampleFeeFlag = {
  label: string;
  amount: number | null;
  severity: "warn" | "needs_clarification" | "info";
  classification: string;
  explanation: string;
};

export type SampleTeardownStep = {
  title: string;
  body: string;
};

export type SampleLeaderboardRow = {
  dealer: string;
  advertisedPrice: number | null;
  cleanOtd: number | null;
  status: string;
  note: string;
  highlight?: boolean;
};

export type SampleScenarioCard = {
  title: string;
  body: string;
};

export const sampleTeardown = {
  vehicle: "2025 Toyota Camry XSE AWD",
  requestLabel: "Camry XSE AWD request",
  sourceType: "Dealer worksheet PDF",
  dealer: "Sample Toyota dealer",
  displayedQuote: {
    salePrice: 38_740,
    docFee: 699,
    taxTitleRegistration: 2_521,
    dealerAddons: 1_294,
    conditionalRebate: -750,
    displayedOtd: 42_504,
  },
  messyQuoteLines: [
    {
      label: "Advertised sale price",
      amount: 38_740,
      note: "Easy to spot, but not the full deal.",
    },
    {
      label: "Doc fee",
      amount: 699,
      note: "Needs to be included in the OTD comparison.",
    },
    {
      label: "Tax/title/registration estimate",
      amount: 2_521,
      note: "Grouped together without backup.",
    },
    {
      label: "Protection package + accessories",
      amount: 1_294,
      note: "Dealer-controlled products mixed into the total.",
    },
    {
      label: "Finance-conditioned rebate",
      amount: -750,
      note: "May require dealer financing or a specific lender.",
    },
  ],
  cleanComparable: {
    cleanOtd: 41_960,
    confidence: "Medium-high",
    reason: "Optional add-ons separated; finance-conditioned rebate needs clarification.",
  },
  flags: [
    {
      label: "Protection package",
      amount: 895,
      severity: "warn",
      classification: "Dealer-controlled add-on",
      explanation: "Ask whether it is mandatory and whether the quote can be written without it.",
    },
    {
      label: "Accessory bundle",
      amount: 399,
      severity: "warn",
      classification: "Dealer-controlled add-on",
      explanation: "Request itemized accessory details and whether the bundle is optional.",
    },
    {
      label: "Finance-conditioned rebate",
      amount: -750,
      severity: "needs_clarification",
      classification: "Conditional incentive",
      explanation: "Confirm whether the price requires dealer financing or a specific lender.",
    },
    {
      label: "Missing VIN/stock",
      amount: null,
      severity: "needs_clarification",
      classification: "Weak comparability",
      explanation: "Ask the dealer to confirm the VIN or stock number before comparing it to another offer.",
    },
  ] satisfies SampleFeeFlag[],
  timeline: [
    {
      title: "Worksheet uploaded",
      body: "PDF, screenshot, email, or pasted offer detected.",
    },
    {
      title: "Lines extracted",
      body: "Sale price, doc fee, tax/title, add-ons, rebates, and conditions separated.",
    },
    {
      title: "Add-ons flagged",
      body: "Protection package, accessories, and unclear fees surfaced.",
    },
    {
      title: "Clean OTD calculated",
      body: "Compare dealers on the number that matters.",
    },
    {
      title: "Counter drafted",
      body: "Ask for revised itemized OTD without non-mandatory add-ons.",
    },
    {
      title: "Approval wall active",
      body: "No money, credit, identity, trade/title, contract, or signature move without buyer approval.",
    },
  ] satisfies SampleTeardownStep[],
  leaderboard: [
    {
      dealer: "Dealer A",
      advertisedPrice: 38_920,
      cleanOtd: 41_880,
      status: "Best clean offer",
      note: "Complete itemized OTD with add-ons removed.",
      highlight: true,
    },
    {
      dealer: "Dealer B",
      advertisedPrice: 38_740,
      cleanOtd: 41_960,
      status: "Lower ad price, weaker comparability",
      note: "Add-ons and finance-conditioned rebate need clarification.",
    },
    {
      dealer: "Dealer C",
      advertisedPrice: 38_600,
      cleanOtd: null,
      status: "Missing itemization",
      note: "Tax/title, VIN, and dealer-installed products not confirmed.",
    },
  ] satisfies SampleLeaderboardRow[],
  approvalWall: [
    "Money or deposit",
    "Credit application",
    "Identity release",
    "Trade/title commitment",
    "Contract or signature",
  ],
  counterDraft:
    "Thanks - please confirm the itemized out-the-door price for this VIN without non-mandatory dealer add-ons. If any dealer-installed products are required, please list each item and whether it can be declined before delivery.",
  scenarios: [
    {
      title: "Protection package reappeared late",
      body: "Sample scenario: a low sale price became easier to compare after the worksheet separated protection package, accessories, doc fee, and tax/title.",
    },
    {
      title: "Monthly payment hid the true comparison",
      body: "Sample scenario: the payment looked lower until term length, add-ons, and fees were separated from the clean OTD number.",
    },
    {
      title: "Missing VIN made the quote weak",
      body: "Sample scenario: OTDZEN marked the quote as weakly comparable until the dealer confirmed VIN, stock number, and itemized fees.",
    },
    {
      title: "Finance-conditioned rebate needed clarification",
      body: "Sample scenario: the offer needed a written answer on whether the rebate required dealer financing or a specific lender.",
    },
  ] satisfies SampleScenarioCard[],
} as const;

export type SampleTeardown = typeof sampleTeardown;
