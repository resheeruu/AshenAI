#!/usr/bin/env node
/**
 * Capture desktop and mobile full-page screenshots of the static AshenAI site
 * for visual review and regression comparison.
 *
 * Usage (from the AshenAI repository root, with Playwright installed):
 *   python3 -m http.server 8000 --directory website &
 *   node website/scripts/capture_visual_baseline.js http://127.0.0.1:8000 <output-dir>
 *
 * Notes:
 * - Dashboard pages are captured in their signed-out state. The static preview
 *   has no bot API or Discord OAuth backend, so signed-in views cannot be
 *   captured here. Signed-out screenshots show the sign-in gate only.
 * - Animations are disabled and reduced motion is emulated so captures are
 *   deterministic across runs.
 * - This script only writes images; it does not compare them. Pixel diffing is
 *   a separate review step.
 */
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

async function loadPlaywright() {
  try {
    return await import("playwright");
  } catch {
    const requireFromCwd = createRequire(path.join(process.cwd(), "noop.js"));
    const resolved = requireFromCwd.resolve("playwright");
    return import(pathToFileURL(resolved).href);
  }
}

const PAGES = [
  "/", "/commands.html", "/status.html", "/guides/", "/privacy.html",
  "/terms.html", "/dashboard/", "/dashboard/insights.html",
  "/dashboard/providers.html", "/dashboard/template-studio.html",
];
const VIEWPORTS = [
  { name: "desktop", width: 1280, height: 800, deviceScaleFactor: 1 },
  { name: "mobile", width: 390, height: 844, deviceScaleFactor: 1, isMobile: true, hasTouch: true },
];
function slugFor(pagePath) {
  const cleaned = pagePath.replace(/^\/+|\/+$/g, "");
  return cleaned === "" ? "index" : cleaned.replace(/[\/.]/g, "_");
}
async function main() {
  const [, , baseUrlArg, outDirArg] = process.argv;
  if (!baseUrlArg || !outDirArg) {
    console.error("Usage: node capture_visual_baseline.js <base-url> <output-dir>");
    process.exit(2);
  }
  let chromium;
  try {
    const playwright = await loadPlaywright();
    chromium = playwright.chromium ?? playwright.default?.chromium;
    if (!chromium) throw new Error("chromium export not found");
  } catch {
    console.error("Playwright is not available. Install it or run where the browser tooling exists.");
    process.exit(3);
  }
  const baseUrl = baseUrlArg.replace(/\/+$/, "");
  fs.mkdirSync(outDirArg, { recursive: true });
  const browser = await chromium.launch();
  let failures = 0;
  try {
    for (const viewport of VIEWPORTS) {
      const context = await browser.newContext({
        viewport: { width: viewport.width, height: viewport.height },
        deviceScaleFactor: viewport.deviceScaleFactor,
        isMobile: Boolean(viewport.isMobile),
        hasTouch: Boolean(viewport.hasTouch),
        reducedMotion: "reduce",
        colorScheme: "dark",
      });
      for (const pagePath of PAGES) {
        const page = await context.newPage();
        const target = `${baseUrl}${pagePath}`;
        const file = path.join(outDirArg, `${slugFor(pagePath)}.${viewport.name}.png`);
        try {
          const response = await page.goto(target, { waitUntil: "networkidle", timeout: 30000 });
          if (!response || !response.ok()) throw new Error(`HTTP ${response ? response.status() : "no response"}`);
          await page.evaluate(() => document.fonts && document.fonts.ready);
          await page.screenshot({ path: file, fullPage: true, animations: "disabled" });
          console.log(`captured ${viewport.name} ${pagePath} -> ${file}`);
        } catch (error) {
          failures += 1;
          console.error(`FAILED ${viewport.name} ${pagePath}: ${error.message}`);
        } finally {
          await page.close();
        }
      }
      await context.close();
    }
  } finally {
    await browser.close();
  }
  if (failures > 0) {
    console.error(`${failures} capture(s) failed.`);
    process.exit(1);
  }
}
main().catch((error) => {
  console.error(error);
  process.exit(1);
});
