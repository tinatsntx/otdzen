export const homePageCopy = {
  hero: {
    eyebrow: "BEFORE YOU VISIT THE DEALER · CLEAN OTD FIRST",
    headline: "See the real price. Counter with confidence.",
    subheadline: "Upload a dealer quote and see the real out-the-door price before you walk in.",
    body: "OTDZEN reads your dealer quote, flags fees in plain English, and compares offers on the clean out-the-door number. Then it suggests counters you copy and send yourself. Dealer outreach is only part of the $99 Texas pilot (apply, not yet open).",
    primaryCta: {
      label: "Start deal check · $19",
    },
    secondaryCta: {
      label: "Upload my quote",
      href: "/audit",
    },
    tertiaryCta: {
      label: "Apply for the $99 Texas pilot",
      href: "/auth?mode=create&next=/app/requests/new",
    },
    trustRow:
      "No dealer kickbacks. No hidden contact sharing. No money, credit, or signature moves without your approval.",
    ctaBoundary: {
      acceptedFormats: "Accepted formats: PDF, screenshot, dealer email, worksheet, or pasted offer.",
      accountRequired:
        "Create a free account, upload your dealer quotes, and compare them on the clean out-the-door number.",
      dealCheckTerms:
        "One-time $19 for one vehicle. No subscription. You send your own counters, and OTDZEN doesn't contact dealers.",
      pilotStatus: "$99 Texas pilot: Not open yet. You can apply.",
    },
  },
  cleanNumber: {
    eyebrow: "THE CLEAN-NUMBER ADVANTAGE",
    heading: "Stop guessing if it’s a good deal.",
    body: "Most car offers are designed to be hard to compare. One dealer shows a discount. Another hides add-ons. Another waits until finance to move the number. OTDZEN turns messy dealer quotes into one clean comparison: the real out-the-door price.",
    steps: [
      "Upload quote",
      "Clean OTD scan",
      "Compare true totals",
      "Counters you send",
      "You approve sensitive steps",
    ],
    supportingLine: "Not a lead form. Not dealer-paid. Not a black-box chatbot.",
  },
  teardownDemo: {
    eyebrow: "SEE THE QUOTE TEARDOWN HAPPEN",
    heading: "A dealer worksheet goes in. A clean OTD board comes out.",
    body: "Most dealer quotes are hard to compare on purpose or by habit: sale price in one place, add-ons somewhere else, rebates with conditions, and tax/title lines that may not be complete. OTDZEN turns the paperwork into a clean deal board before you spend hours at the store.",
    steps: [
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
    ],
    primaryCta: {
      label: "Run sample teardown",
      href: "/sample-teardown",
    },
    secondaryCta: {
      label: "Upload my quote",
      href: "/audit",
    },
    proofCards: [
      {
        title: "Sample teardown: Dealer add-ons surfaced",
        body: "A low sale price became easier to compare after the worksheet separated protection package, accessories, doc fee, and tax/title.",
      },
      {
        title: "Sample teardown: Monthly payment reframed",
        body: "The payment looked lower until term length, add-ons, and fees were separated from the clean OTD number.",
      },
      {
        title: "Sample teardown: Missing VIN flagged",
        body: "OTDZEN marked the quote as weakly comparable until the dealer confirmed VIN, stock number, and itemized fees.",
      },
    ],
  },
  proofCards: [
    {
      title: "Know the real number",
      body: "Compare dealers on clean total OTD — not monthly-payment theater.",
    },
    {
      title: "Catch buried add-ons",
      body: "See doc fees, protection packages, accessories, and finance-conditioned rebates before the finance office.",
    },
    {
      title: "Keep your contact info private",
      body: "OTDZEN masks your direct phone and email until you decide to release them.",
    },
    {
      title: "Approve only what matters",
      body: "No money, credit, identity release, or signature moves without your explicit approval.",
    },
  ],
  productMock: {
    signals: [
      {
        label: "QUOTE SCAN",
        value: "PDF, email, screenshot, or pasted offer",
      },
      {
        label: "FEE FLAGS",
        value: "Add-ons and conditions surfaced",
      },
      {
        label: "CLEAN OTD LEADERBOARD",
        value: "Dealers compared by true total",
      },
      {
        label: "APPROVAL GATES",
        value: "Money, credit, identity, and signature protected",
      },
    ],
    comparison: {
      heading: "Clean OTD comparison",
      requestLabel: "Camry XSE AWD request",
      badge: "BEST CLEAN OFFER | Synthetic example, not dealer offers",
      offers: [
        {
          dealer: "North City Toyota",
          quoted: "$41,980",
          clean: "$40,860",
          flags: "Clean total",
          highlight: true,
        },
        {
          dealer: "River Bend Toyota",
          quoted: "$42,490",
          clean: "$41,720",
          flags: "$495 protection package",
          highlight: false,
        },
        {
          dealer: "West Loop Toyota",
          quoted: "$42,640",
          clean: "$42,110",
          flags: "$399 accessory add-on",
          highlight: false,
        },
      ],
    },
    approval: {
      title: "Approval needed",
      body: "Dealer wants a refundable deposit to hold inbound inventory.",
      explainer:
        "OTDZEN explains the request, what changes if you approve it, and what happens if you wait.",
    },
    conversation: {
      title: "Conversation summary",
      lines: [
        "Dealer reduced add-ons after fee challenge.",
        "Target OTD is now within $360 of buyer threshold.",
        "Next step is buyer approval, not another back-and-forth.",
      ],
    },
  },
  education: {
    eyebrow: "WHY BUYERS USE OTDZEN",
    heading: "The monthly payment is not the deal. The out-the-door price is.",
    body: "A lower monthly payment can hide a longer term, extra products, or fees that appear late in the process. OTDZEN keeps the focus on the number that matters: the complete amount required to buy the car.",
    bullets: [
      "Turn messy dealer paperwork into a clean quote breakdown.",
      "See which fees are mandatory, optional, suspicious, or unclear.",
      "Compare dealers before you spend hours at the store.",
    ],
  },
  trust: {
    eyebrow: "Trust",
    heading: "Protected by policy gates, not pressure.",
    body: "OTDZEN is buyer-paid and dealer-independent. It can organize quotes, compare true totals, and prepare digital counters, but sensitive moves stay gated until the buyer approves them.",
    modules: [
      {
        title: "Clean OTD, not gimmick pricing",
        body: "OTDZEN ranks quotes on the real out-the-door number instead of low sale-price bait.",
      },
      {
        title: "Fee flags and suspicious line items",
        body: "Doc fees, mandatory add-ons, finance-conditioned rebates, and unclear charges are pulled forward before they become a finance-office surprise.",
      },
      {
        title: "Masked dealer communication",
        body: "Your direct phone and email stay protected until you decide it is time to release them.",
      },
      {
        title: "Buyer approval wall",
        body: "No money, credit, identity release, title, trade, contract, or signature move crosses the line without explicit buyer approval.",
      },
      {
        title: "Audit trail and quote evidence",
        body: "Messages, pricing changes, flags, and approvals remain attributable and reviewable instead of disappearing into a chatbot transcript.",
      },
    ],
  },
  productPreview: {
    eyebrow: "Product preview",
    heading: "A clean comparison board before the finance office.",
    body: "The buyer workspace keeps dealer offers, add-ons, approvals, and quote evidence organized around the number that matters: complete out-the-door cost.",
  },
  finalCta: {
    heading: "Before you sign, check the clean number.",
    body: "Upload a worksheet, dealer quote, email, screenshot, or pasted offer. OTDZEN turns it into a plain-English out-the-door breakdown and shows what to question next.",
    primaryCta: {
      label: "Upload my quote",
      href: "/audit",
    },
    secondaryCta: {
      label: "Apply for the $99 Texas pilot",
      href: "/auth?mode=create&next=/app/requests/new",
    },
    trustMicrocopy:
      "OTDZEN is buyer-paid and dealer-independent. Sensitive actions stay gated until you approve them.",
    pilotStatus: "$99 Texas pilot: Not open yet. You can apply.",
  },
} as const;

export type HomePageCopy = typeof homePageCopy;

export const quoteAuditCopy = {
  acceptedFormats: "Accepted formats: PDF, PNG, JPG, JPEG, screenshot, dealer email, worksheet, or pasted offer.",
  noAccount:
    "First teardown can run without a buyer account. Create a workspace only when you want to save or compare quotes. The $99 Texas pilot (apply, not yet open) also starts from a workspace.",
  privacyNote:
    "First teardown can run without a buyer account. No dealer outreach starts from this audit.",
  documentSafety:
    "Do not include credit application details, Social Security numbers, bank information, or driver's license images.",
  loadingSteps: [
    "Reading the quote...",
    "Finding sale price, rebates, taxes, and fees...",
    "Checking add-ons and unclear lines...",
    "Preparing your clean OTD breakdown...",
  ],
  loadingState: "Preparing your clean OTD breakdown...",
  slowLoadingState:
    "This is taking longer than usual. You can keep waiting, cancel and retry, or paste the quote text instead.",
  widgetFailure:
    "The audit tool did not load. Refresh the page or paste the quote text instead.",
  unsupportedFile:
    "That file type is not supported yet. Upload a PDF, PNG, JPG, screenshot, worksheet, or paste the offer text.",
  heicUnsupported:
    "iPhone photo files may need to be saved as a screenshot, JPG, PNG, or PDF before upload. You can also paste the quote text.",
  fileTooLarge: "That file is too large. Try a smaller screenshot, PDF, or paste the quote text.",
  missingContent:
    "We could not find enough pricing details. Upload a clearer quote, paste the dealer email, or include sale price, fees, taxes, add-ons, and total due.",
  networkFailure: "The audit response could not be loaded. Your input is still here. Try again or paste the quote text.",
  lowConfidence:
    "We found the quote, but a few lines are unclear. Review the highlighted items before using the reply.",
  parseFailure:
    "We could not read enough pricing detail to compare this offer. Paste the itemized quote text or ask the dealer for a written itemized OTD quote.",
  resultBridge: "Save this teardown to a workspace when you want to compare more quotes or keep the approval trail.",
} as const;

export const trustCenterCopy = {
  boundaryHeading: "What stays buyer-controlled",
  boundaryBody:
    "OTDZEN can organize quotes, compare true totals, and prepare digital counters. It does not move money, credit, identity, title, trade, contract, or signature steps without explicit buyer approval.",
  canHelpHeading: "OTDZEN can help with",
  willNotHeading: "OTDZEN will not do without approval",
  canHelp: [
    "Request itemized OTD",
    "Flag suspicious fees",
    "Compare clean OTD",
    "Draft digital counters",
    "Keep quote evidence",
  ],
  willNot: [
    "Release direct identity",
    "Authorize deposit/payment",
    "Submit credit application",
    "Accept contract/signature terms",
    "Move title/trade commitments",
  ],
  primaryCta: {
    label: "Audit my quote",
    href: "/audit",
  },
  secondaryCta: {
    label: "Create buyer workspace",
    href: "/auth?mode=create&next=/app/requests/new",
  },
} as const;

export const dashboardCopy = {
  emptyHeading: "Start with one written quote.",
  emptyBody:
    "Upload a dealer worksheet, email, screenshot, or pasted offer. OTDZEN will turn it into a clean OTD breakdown and show what to question next.",
  primaryAction: {
    label: "Upload quote",
    href: "/audit",
  },
  secondaryAction: {
    label: "Create vehicle request",
    href: "/app/requests/new",
  },
} as const;

export type QuoteAuditCopy = typeof quoteAuditCopy;
export type TrustCenterCopy = typeof trustCenterCopy;
export type DashboardCopy = typeof dashboardCopy;
