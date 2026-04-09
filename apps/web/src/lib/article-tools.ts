export type ArticleToolKind =
  | "email_builder"
  | "finance_checker"
  | "inspection_checklist"
  | "budget_planner"
  | "ownership_comparator";

export type ArticleToolSummary = {
  kind: ArticleToolKind;
  badge: string;
  title: string;
  teaser: string;
  cta: string;
};

const ARTICLE_TOOL_SUMMARIES: Record<string, ArticleToolSummary> = {
  "how-to-ask-for-an-out-the-door-price-by-email": {
    kind: "email_builder",
    badge: "Includes email builder",
    title: "OTD email builder",
    teaser:
      "Generate a cleaner first-contact email with the exact vehicle, ZIP, and anti-payment-language guardrails already baked in.",
    cta: "Build my OTD email",
  },
  "finance-office-red-flags-rate-markups-and-add-ons": {
    kind: "finance_checker",
    badge: "Includes finance calculator",
    title: "Finance office deal checker",
    teaser:
      "See payment structure, total interest, rate-markup drag, and how much optional products are really adding to the contract.",
    cta: "Check my finance structure",
  },
  "used-car-inspection-checklist-before-you-buy": {
    kind: "inspection_checklist",
    badge: "Includes inspection scorecard",
    title: "Used-car inspection scorecard",
    teaser:
      "Work through the visit, paperwork, and deposit questions in one checklist and get a clear proceed-or-pause recommendation.",
    cta: "Run the inspection scorecard",
  },
  "first-time-car-buyer-playbook": {
    kind: "budget_planner",
    badge: "Includes budget planner",
    title: "First-time buyer budget planner",
    teaser:
      "Turn a comfortable monthly transportation budget into a realistic payment cap, financing ceiling, and rough OTD limit.",
    cta: "Plan my budget",
  },
  "new-vs-used-car-how-to-decide-with-total-cost-in-mind": {
    kind: "ownership_comparator",
    badge: "Includes comparison tool",
    title: "New vs. used ownership comparator",
    teaser:
      "Compare net ownership cost, financing drag, recurring expense load, and resale recovery side by side.",
    cta: "Compare new vs. used",
  },
};

export function getArticleToolSummary(slug: string) {
  return ARTICLE_TOOL_SUMMARIES[slug] ?? null;
}

export function hasArticleTool(slug: string) {
  return Boolean(getArticleToolSummary(slug));
}

export function getArticleToolCount(slugs: string[]) {
  return slugs.filter(hasArticleTool).length;
}
