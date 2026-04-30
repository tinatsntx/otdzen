export const marketingLinks = [
  { href: "/#product", label: "Product", match: "home" },
  { href: "/#how-it-works", label: "How it works", match: "home" },
  { href: "/#pricing", label: "Pricing", match: "home" },
  { href: "/trust", label: "Trust Center", match: "home" },
  { href: "/articles", label: "Articles", match: "articles" },
] as const;

export type MarketingSection = (typeof marketingLinks)[number]["match"];
