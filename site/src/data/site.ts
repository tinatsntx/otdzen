export const previewOrigin =
  import.meta.env.SITE_URL?.replace(/\/+$/, "") ||
  "https://otdzen-buyer-guide.tinatsntx.chatgpt.site";

export const siteEnvironment =
  import.meta.env.SITE_ENV === "production" ? "production" : "preview";

export const isPreview = siteEnvironment !== "production";

export const navigation = [
  { href: "/how-it-works", label: "How it works" },
  { href: "/teardown", label: "Teardown" },
  { href: "/calculator", label: "Calculator" },
  { href: "/dealer-fee-checker", label: "Fee checker" },
  { href: "/articles", label: "Guides" },
  { href: "/trust", label: "Trust" },
] as const;

export const supportEmail = "quotes@otdzen.com";
