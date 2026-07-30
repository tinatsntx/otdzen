export const routes = [
  { path: "/", changefreq: "weekly", priority: "1.0" },
  { path: "/how-it-works", changefreq: "weekly", priority: "0.7" },
  { path: "/teardown", changefreq: "weekly", priority: "0.9" },
  { path: "/calculator", changefreq: "weekly", priority: "0.9" },
  { path: "/dealer-fee-checker", changefreq: "weekly", priority: "0.8" },
  { path: "/articles", changefreq: "weekly", priority: "0.8" },
  {
    path: "/articles/finance-office-red-flags-rate-markups-and-add-ons",
    changefreq: "weekly",
    priority: "0.7",
  },
  {
    path: "/articles/first-time-car-buyer-playbook",
    changefreq: "weekly",
    priority: "0.7",
  },
  {
    path: "/articles/how-to-ask-for-an-out-the-door-price-by-email",
    changefreq: "weekly",
    priority: "0.7",
  },
  {
    path: "/articles/new-vs-used-car-how-to-decide-with-total-cost-in-mind",
    changefreq: "weekly",
    priority: "0.7",
  },
  {
    path: "/articles/used-car-inspection-checklist-before-you-buy",
    changefreq: "weekly",
    priority: "0.7",
  },
  { path: "/trust", changefreq: "weekly", priority: "0.5" },
  { path: "/access", changefreq: "weekly", priority: "0.5" },
  { path: "/faq", changefreq: "weekly", priority: "0.7" },
  { path: "/privacy-policy", changefreq: "monthly", priority: "0.3" },
  { path: "/terms-and-conditions", changefreq: "monthly", priority: "0.3" },
] as const;
