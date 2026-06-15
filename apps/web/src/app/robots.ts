import type { MetadataRoute } from "next";
import { SITE_URL, absoluteUrl } from "@/lib/seo";

export default function robots(): MetadataRoute.Robots {
  return {
    host: SITE_URL,
    rules: {
      allow: [
        "/",
        "/articles/",
        "/audit",
        "/sample-teardown",
        "/dealer-fee-checker",
        "/out-the-door-price-calculator",
        "/trust",
        "/privacy-policy",
        "/terms-and-conditions",
      ],
      disallow: [
        "/access",
        "/api/",
        "/app/",
        "/auth",
        "/compare",
        "/requests/",
        "/webhooks.txt",
      ],
      userAgent: "*",
    },
    sitemap: absoluteUrl("/sitemap.xml"),
  };
}
