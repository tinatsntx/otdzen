import assert from "node:assert/strict";
import { readFile, stat } from "node:fs/promises";

const root = new URL("../dist/client/", import.meta.url);
const routes = [
  "/",
  "/how-it-works",
  "/teardown",
  "/calculator",
  "/dealer-fee-checker",
  "/articles",
  "/articles/finance-office-red-flags-rate-markups-and-add-ons",
  "/articles/first-time-car-buyer-playbook",
  "/articles/how-to-ask-for-an-out-the-door-price-by-email",
  "/articles/new-vs-used-car-how-to-decide-with-total-cost-in-mind",
  "/articles/used-car-inspection-checklist-before-you-buy",
  "/trust",
  "/access",
  "/faq",
  "/privacy-policy",
  "/terms-and-conditions",
];
const fileFor = (route) =>
  route === "/" ? new URL("index.html", root) : new URL(`${route.slice(1)}/index.html`, root);
const match = (html, expression, label) => {
  const result = html.match(expression);
  assert.ok(result?.[1], label);
  return result[1];
};

const titles = new Set();
const descriptions = new Set();
for (const route of routes) {
  const html = await readFile(fileFor(route), "utf8");
  const title = match(html, /<title>([^<]+)<\/title>/, `${route}: title`);
  const description = match(
    html,
    /<meta name="description" content="([^"]+)"/,
    `${route}: description`,
  );
  assert.ok(title.length <= 60, `${route}: title is ${title.length} characters`);
  assert.ok(
    description.length >= 120 && description.length <= 158,
    `${route}: description is ${description.length} characters`,
  );
  assert.ok(!titles.has(title), `${route}: unique title`);
  assert.ok(!descriptions.has(description), `${route}: unique description`);
  titles.add(title);
  descriptions.add(description);
  assert.match(html, /<link rel="canonical" href="https:\/\/[^"]+"/, `${route}: canonical`);
  assert.match(html, /<meta name="robots" content="noindex, nofollow"/, `${route}: noindex`);
  for (const property of ["og:title", "og:description", "og:url", "og:type", "og:image"]) {
    assert.match(html, new RegExp(`<meta property="${property}" content="[^"]+"`), `${route}: ${property}`);
  }
  assert.equal((html.match(/<h1(?:\s|>)/g) || []).length, 1, `${route}: one h1`);
}

assert.equal((await stat(new URL("404.html", root))).isFile(), true, "custom 404 exists");
assert.equal(
  await readFile(new URL("robots.txt", root), "utf8"),
  "User-agent: *\nDisallow: /\n",
  "preview robots disallows all",
);
const sitemap = await readFile(new URL("sitemap.xml", root), "utf8");
assert.equal((sitemap.match(/<url>/g) || []).length, routes.length, "sitemap covers every route");
for (const route of routes) {
  assert.ok(sitemap.includes(route === "/" ? "</loc>" : `${route}</loc>`), `${route}: sitemap`);
}

console.log(`Output integrity: ${routes.length} routes plus custom 404 passed.`);
