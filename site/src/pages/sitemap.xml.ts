import type { APIRoute } from "astro";
import { routes } from "../data/routes";
import { previewOrigin } from "../data/site";

const escapeXml = (value: string) =>
  value.replace(/[<>&'"]/g, (character) => {
    const entities: Record<string, string> = {
      "<": "&lt;",
      ">": "&gt;",
      "&": "&amp;",
      "'": "&apos;",
      '"': "&quot;",
    };
    return entities[character] || character;
  });

export const GET: APIRoute = () => {
  const lastmod = import.meta.env.BUILD_DATE || new Date().toISOString().slice(0, 10);
  const urls = routes
    .map(
      (route) => `<url>
  <loc>${escapeXml(`${previewOrigin}${route.path}`)}</loc>
  <lastmod>${escapeXml(lastmod)}</lastmod>
  <changefreq>${route.changefreq}</changefreq>
  <priority>${route.priority}</priority>
</url>`,
    )
    .join("\n");
  const body = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls}
</urlset>
`;
  return new Response(body, {
    headers: { "Content-Type": "application/xml; charset=utf-8" },
  });
};
