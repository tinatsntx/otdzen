import type { APIRoute } from "astro";
import { isPreview, previewOrigin } from "../data/site";

export const GET: APIRoute = () => {
  const body = isPreview
    ? "User-agent: *\nDisallow: /\n"
    : `User-agent: *\nAllow: /\nSitemap: ${previewOrigin}/sitemap.xml\n`;
  return new Response(body, {
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
};
