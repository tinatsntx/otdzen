import type { MetadataRoute } from "next";
import { getAllArticleSummaries } from "@/lib/articles";
import { absoluteUrl } from "@/lib/seo";

const publicPages: Array<{
  changeFrequency: MetadataRoute.Sitemap[number]["changeFrequency"];
  lastModified: string;
  path: string;
  priority: number;
}> = [
  { changeFrequency: "weekly", lastModified: "2026-04-30", path: "/", priority: 1 },
  { changeFrequency: "weekly", lastModified: "2026-04-30", path: "/articles", priority: 0.9 },
  { changeFrequency: "weekly", lastModified: "2026-04-30", path: "/audit", priority: 0.9 },
  { changeFrequency: "weekly", lastModified: "2026-06-15", path: "/sample-teardown", priority: 0.9 },
  { changeFrequency: "weekly", lastModified: "2026-06-15", path: "/dealer-fee-checker", priority: 0.85 },
  { changeFrequency: "weekly", lastModified: "2026-06-15", path: "/out-the-door-price-calculator", priority: 0.85 },
  { changeFrequency: "monthly", lastModified: "2026-04-30", path: "/trust", priority: 0.7 },
  { changeFrequency: "monthly", lastModified: "2026-04-22", path: "/privacy-policy", priority: 0.4 },
  { changeFrequency: "monthly", lastModified: "2026-04-22", path: "/terms-and-conditions", priority: 0.4 },
];

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const articles = await getAllArticleSummaries();

  return [
    ...publicPages.map((page) => ({
      changeFrequency: page.changeFrequency,
      lastModified: page.lastModified,
      priority: page.priority,
      url: absoluteUrl(page.path),
    })),
    ...articles.map((article) => ({
      changeFrequency: "monthly" as const,
      lastModified: article.dateModified,
      priority: 0.75,
      url: absoluteUrl(`/articles/${article.slug}`),
    })),
  ];
}
