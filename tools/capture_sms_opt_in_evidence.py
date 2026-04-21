from __future__ import annotations

import argparse
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright


DEFAULT_PATHS = (
    "/auth?mode=create&next=%2Fapp%2Frequests%2Fnew",
    "/app/requests/new",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Capture OTDZEN SMS opt-in UI evidence screenshots.")
    parser.add_argument("--base-url", default="http://127.0.0.1:3000", help="Website origin to capture.")
    parser.add_argument("--output-dir", default="output/sms-opt-in-evidence", help="Directory for PNG screenshots.")
    parser.add_argument("--path", action="append", dest="paths", help="Path to capture. Repeatable.")
    return parser.parse_args()


def screenshot_name(path: str) -> str:
    normalized = path.strip("/").replace("/", "-").replace("?", "_").replace("&", "_").replace("=", "-")
    return f"{normalized or 'home'}.png"


def main() -> None:
    args = parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    paths = tuple(args.paths or DEFAULT_PATHS)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1400})
        for path in paths:
            url = urljoin(args.base_url.rstrip("/") + "/", path.lstrip("/"))
            page.goto(url, wait_until="networkidle")
            page.screenshot(path=output_dir / screenshot_name(path), full_page=True)
        browser.close()

    print(f"Captured {len(paths)} screenshot(s) in {output_dir}")


if __name__ == "__main__":
    main()
