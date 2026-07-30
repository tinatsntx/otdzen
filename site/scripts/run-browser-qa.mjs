import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { chromium } from "playwright";

const baseUrl = (process.env.QA_BASE_URL || "http://127.0.0.1:4322").replace(/\/+$/, "");
const authToken = process.env.QA_AUTH_TOKEN || "";
const evidenceRoot = new URL("../evidence/", import.meta.url).pathname.slice(1);
const screenshotDirectory = join(evidenceRoot, "screenshots");
await mkdir(screenshotDirectory, { recursive: true });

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
const auditedRoutes = ["/", "/teardown", "/calculator", "/dealer-fee-checker", "/access"];
const viewports = [360, 768, 1024, 1280];
const report = {
  baseUrl,
  generatedAt: new Date().toISOString(),
  routes: {},
  screenshots: [],
  axe: {},
  reducedMotion: {},
  keyboard: {},
  form: {},
  redirects: {},
};
const linkStatusCache = new Map();

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({
  extraHTTPHeaders: authToken
    ? { "OAI-Sites-Authorization": `Bearer ${authToken}` }
    : {},
});

for (const route of routes) {
  const page = await context.newPage();
  const errors = [];
  const warnings = [];
  const externalRequests = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
    if (message.type() === "warning") warnings.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => {
    const requestUrl = new URL(request.url());
    if (requestUrl.origin !== new URL(baseUrl).origin) externalRequests.push(request.url());
  });
  await page.setViewportSize({ width: 360, height: 900 });
  const response = await page.goto(`${baseUrl}${route}`, { waitUntil: "networkidle" });
  assert.equal(response?.status(), 200, `${route}: HTTP 200`);
  const dimensions = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  assert.ok(dimensions.scrollWidth <= 360, `${route}: no 360px page overflow`);
  assert.equal(errors.length, 0, `${route}: console errors: ${errors.join(" | ")}`);
  assert.equal(warnings.length, 0, `${route}: console warnings: ${warnings.join(" | ")}`);
  assert.deepEqual(externalRequests, [], `${route}: no third-party requests`);

  const links = await page.locator("a[href]").evaluateAll((anchors) =>
    anchors.map((anchor) => anchor.getAttribute("href")).filter(Boolean),
  );
  const broken = [];
  for (const href of [...new Set(links)]) {
    if (/^(?:mailto:|tel:|https?:\/\/)/.test(href) && !href.startsWith(baseUrl)) continue;
    const target = new URL(href, `${baseUrl}${route}`);
    if (target.origin !== new URL(baseUrl).origin) continue;
    const requestUrl = `${target.origin}${target.pathname}${target.search}`;
    let status = linkStatusCache.get(requestUrl);
    if (status === undefined) {
      let linkResponse = await context.request.get(requestUrl, { maxRedirects: 5 });
      if (linkResponse.status() >= 500) {
        linkResponse = await context.request.get(requestUrl, { maxRedirects: 5 });
      }
      status = linkResponse.status();
      linkStatusCache.set(requestUrl, status);
    }
    if (status >= 400) broken.push(`${href} (${status})`);
    if (target.hash && target.pathname === route) {
      const exists = await page.locator(target.hash).count();
      if (exists === 0) broken.push(`${href} (missing fragment)`);
    }
  }
  assert.deepEqual(broken, [], `${route}: broken links`);
  report.routes[route] = {
    status: response?.status(),
    consoleErrors: errors.length,
    consoleWarnings: warnings.length,
    scrollWidth: dimensions.scrollWidth,
    linksChecked: links.length,
    brokenLinks: broken,
    externalRequests,
  };
  await page.close();
}

for (const route of auditedRoutes) {
  report.axe[route] = {};
  report.reducedMotion[route] = {};
  for (const width of viewports) {
    const page = await context.newPage();
    const errors = [];
    const warnings = [];
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
      if (message.type() === "warning") warnings.push(message.text());
    });
    page.on("pageerror", (error) => errors.push(error.message));
    await page.setViewportSize({ width, height: 900 });
    await page.goto(`${baseUrl}${route}`, { waitUntil: "networkidle" });
    const slug = route === "/" ? "home" : route.slice(1).replaceAll("/", "-");
    const filename = `${slug}-${width}.png`;
    await page.screenshot({ path: join(screenshotDirectory, filename) });
    report.screenshots.push(`screenshots/${filename}`);
    assert.equal(errors.length, 0, `${route} ${width}: console errors`);
    assert.equal(warnings.length, 0, `${route} ${width}: console warnings`);
    if (width === 1280) {
      const axe = await new AxeBuilder({ page }).analyze();
      const critical = axe.violations.filter((item) => item.impact === "critical");
      const serious = axe.violations.filter((item) => item.impact === "serious");
      report.axe[route] = {
        critical: critical.length,
        serious: serious.length,
        violations: axe.violations.map((item) => ({
          id: item.id,
          impact: item.impact,
          nodes: item.nodes.length,
        })),
      };
      assert.equal(critical.length, 0, `${route}: axe critical`);
      assert.equal(serious.length, 0, `${route}: axe serious`);
    }
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.reload({ waitUntil: "networkidle" });
    const motion = await page.evaluate(() =>
      document
        .getAnimations()
        .map((animation) => ({
          duration: Number(animation.effect?.getComputedTiming().duration || 0),
          playState: animation.playState,
        }))
        .filter((animation) => animation.duration > 1),
    );
    report.reducedMotion[route][width] = motion;
    assert.deepEqual(motion, [], `${route} ${width}: reduced motion`);
    await page.close();
  }
}

{
  const page = await context.newPage();
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(`${baseUrl}/teardown`, { waitUntil: "networkidle" });
  const tabOrder = [];
  const activeLabel = () =>
    page.evaluate(() => {
      const element = document.activeElement;
      if (!(element instanceof HTMLElement)) return "none";
      return (
        element.getAttribute("aria-label") ||
        element.textContent?.replace(/\s+/g, " ").trim().slice(0, 100) ||
        element.tagName.toLowerCase()
      );
    });
  for (let count = 0; count < 30; count += 1) {
    await page.keyboard.press("Tab");
    const label = await activeLabel();
    tabOrder.push(label);
    if ((await page.locator('[role="tab"]:focus').count()) === 1) break;
  }
  assert.equal(await page.locator('[role="tab"]:focus').count(), 1, "keyboard reaches worksheet tab");
  const selectedWorksheets = [await page.locator('[role="tab"][aria-selected="true"]').textContent()];
  for (let count = 0; count < 3; count += 1) {
    await page.keyboard.press("ArrowRight");
    selectedWorksheets.push(await page.locator('[role="tab"][aria-selected="true"]').textContent());
  }
  assert.deepEqual(
    selectedWorksheets.map((value) => value?.replace(/\s+/g, " ").trim().slice(0, 11)),
    ["Worksheet A", "Worksheet B", "Worksheet C", "Worksheet D"],
    "keyboard selects all worksheets",
  );
  await page.keyboard.press("Tab");
  tabOrder.push(await activeLabel());
  assert.match(await activeLabel(), /Show flagged only/, "flagged toggle next");
  await page.keyboard.press("Enter");
  assert.equal(await page.locator("[data-flagged-toggle]").getAttribute("aria-pressed"), "true");
  await page.keyboard.press("Tab");
  tabOrder.push(await activeLabel());
  await page.keyboard.press("Tab");
  tabOrder.push(await activeLabel());
  assert.match(await activeLabel(), /Compare all four/, "comparison control reached");
  await page.keyboard.press("Enter");
  assert.equal(await page.locator("[data-comparison-dialog]").getAttribute("open"), "");
  for (let count = 0; count < 20; count += 1) {
    await page.keyboard.press("Tab");
    const label = await activeLabel();
    tabOrder.push(label);
    if (label === "OTD") break;
  }
  assert.equal(await activeLabel(), "OTD", "sortable OTD header reached");
  await page.keyboard.press("Enter");
  assert.equal(
    await page.locator('th:has([data-sort="outTheDoorPrice"])').getAttribute("aria-sort"),
    "descending",
  );
  await page.keyboard.press("Escape");
  assert.equal(await page.locator("[data-comparison-dialog]").getAttribute("open"), null);

  await page.locator("[data-flagged-toggle]").focus();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  tabOrder.push(await activeLabel());
  await page.keyboard.press("Enter");
  assert.equal(
    await page.locator('.line-group > button[aria-expanded="true"]').count(),
    6,
    "expand-all opens six groups",
  );
  await page.keyboard.press("Enter");
  assert.equal(
    await page.locator('.line-group > button[aria-expanded="true"]').count(),
    0,
    "collapse-all closes six groups",
  );
  const firstGroup = page.locator(".line-group > button").first();
  await firstGroup.focus();
  await page.keyboard.press("Enter");
  assert.equal(await firstGroup.getAttribute("aria-expanded"), "true");
  await page.keyboard.press("Escape");
  assert.equal(await firstGroup.getAttribute("aria-expanded"), "false");

  const copy = page.locator("[data-copy-message]");
  await copy.focus();
  await page.keyboard.press("Enter");
  await page.waitForTimeout(100);
  assert.match(await page.locator("[data-copy-status]").textContent(), /Copied|Copy failed/);

  let footerReached = false;
  for (let count = 0; count < 80; count += 1) {
    await page.keyboard.press("Tab");
    const label = await activeLabel();
    tabOrder.push(label);
    footerReached = await page.evaluate(
      () => document.activeElement?.closest("footer") !== null,
    );
    if (footerReached) break;
  }
  assert.equal(footerReached, true, "keyboard reaches footer");
  report.keyboard = {
    selectedWorksheets: selectedWorksheets.map((value) => value?.replace(/\s+/g, " ").trim()),
    groupEnterExpand: true,
    groupEscapeCollapse: true,
    flaggedToggle: true,
    comparisonOpenAndSort: true,
    messageCopy: true,
    footerReached,
    tabOrder,
  };
  await page.close();
}

{
  const page = await context.newPage();
  await page.goto(`${baseUrl}/access`, { waitUntil: "networkidle" });
  await page.getByLabel("First name").fill("Codex QA");
  await page.getByLabel("Email", { exact: true }).fill("codex-qa@example.com");
  await page.getByLabel("ZIP code").fill("75001");
  await page.getByLabel("Shopping timeframe").selectOption("Just researching");
  await page.getByLabel("How did you hear about OTDZEN?").selectOption("Other");
  await page.getByLabel(/I agree to receive email/).check();
  await page.waitForTimeout(3100);
  await page.getByRole("button", { name: "Request founding access" }).press("Enter");
  await page.locator("[data-access-success]").waitFor({ state: "visible" });
  assert.match(await page.locator("[data-access-success]").textContent(), /codex-qa@example\.com/);
  report.form = {
    submitted: true,
    successEmailShown: true,
    syntheticEmail: "codex-qa@example.com",
  };
  await page.close();
}

for (const [source, expected] of Object.entries({
  "/sample-teardown": { status: 301, location: "/teardown" },
  "/out-the-door-price-calculator": { status: 301, location: "/calculator" },
  "/audit": { status: 302, location: "/teardown" },
})) {
  const response = await context.request.get(`${baseUrl}${source}`, { maxRedirects: 0 });
  assert.equal(response.status(), expected.status, `${source}: redirect status`);
  assert.equal(new URL(response.headers().location).pathname, expected.location, `${source}: redirect target`);
  report.redirects[source] = {
    status: response.status(),
    location: response.headers().location,
  };
}

{
  const response = await context.request.get(`${baseUrl}/definitely-not-a-page`, {
    maxRedirects: 0,
  });
  assert.equal(response.status(), 404, "deliberate 404 status");
  const headers = response.headers();
  const expectedHeaders = {
    "content-security-policy":
      "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "referrer-policy": "strict-origin-when-cross-origin",
    "strict-transport-security": "max-age=31536000; includeSubDomains; preload",
    "x-content-type-options": "nosniff",
  };
  for (const [name, value] of Object.entries(expectedHeaders)) {
    assert.equal(headers[name], value, `404: ${name}`);
  }
  report.notFound = { status: response.status(), headers: expectedHeaders };
}

await browser.close();
await writeFile(join(evidenceRoot, "browser-qa.json"), `${JSON.stringify(report, null, 2)}\n`);
console.log(
  `Browser QA passed: ${routes.length} routes, ${report.screenshots.length} screenshots, ` +
    `${auditedRoutes.length} axe audits, keyboard flow, redirects, 404, and D1 form.`,
);
