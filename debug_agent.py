"""
Autonomous UI probe for Mia (Next.js at localhost:3000).

Requires:
  pip install -r requirements.agent.txt
  playwright install chromium

Usage:
  python debug_agent.py              # loop forever (5s between cycles)
  MIA_DEBUG_LOOP=0 python debug_agent.py   # single run
  HEADLESS=1 MIA_DEBUG_LOOP=0 python debug_agent.py
  MIA_URL=http://127.0.0.1:3000 python debug_agent.py
"""

from __future__ import annotations

import os
import re
import time
import traceback

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

URL = os.environ.get("MIA_URL", "http://localhost:3000")
HEADLESS = os.environ.get("HEADLESS", "0") == "1"
LOOP = os.environ.get("MIA_DEBUG_LOOP", "1") == "1"
SLEEP_BETWEEN = float(os.environ.get("MIA_DEBUG_SLEEP", "5"))
TIMEOUT_MS = int(os.environ.get("MIA_TIMEOUT_MS", "60000"))


def _ignorable_console(text: str) -> bool:
    t = text or ""
    return bool(
        re.search(r"failed to fetch|networkerror|websocket|404|ECONNREFUSED|Loading chunk", t, re.I)
    )


def wait_dashboard(page) -> None:
    page.wait_for_selector(".react-grid-layout", timeout=TIMEOUT_MS)
    page.wait_for_selector(".react-grid-item", timeout=TIMEOUT_MS)


def goto_home_clean_storage(page) -> None:
    page.goto(URL, wait_until="domcontentloaded")
    page.evaluate(
        """() => {
      for (const k of Object.keys(localStorage)) {
        if (k.startsWith('mia-')) localStorage.removeItem(k);
      }
    }"""
    )
    page.reload(wait_until="domcontentloaded")
    wait_dashboard(page)


def ensure_edit_mode_on(page) -> None:
    page.get_by_role("button", name="Customisation").click()
    edit_btn = page.get_by_role("button", name=re.compile(r"Edit Mode"))
    if "OFF" in (edit_btn.inner_text() or ""):
        edit_btn.click()
    page.get_by_role("button", name="Edit Mode: ON").wait_for(state="visible", timeout=10000)


def test_ui() -> list[str]:
    errors: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        def on_console(msg) -> None:
            if msg.type == "error":
                console_errors.append(msg.text)

        def on_page_error(err) -> None:
            page_errors.append(str(err))

        page.on("console", on_console)
        page.on("pageerror", on_page_error)

        try:
            goto_home_clean_storage(page)
            initial = page.locator(".react-grid-item").count()
            if initial == 0:
                errors.append("No widgets on dashboard after load")

            ensure_edit_mode_on(page)
            page.get_by_role("button", name="Show widget library").click()
            page.get_by_role("heading", name="Drag or Click To Add").wait_for(state="visible", timeout=10000)

            page.get_by_test_id("widget-library-list").get_by_text("Brain Panel", exact=True).click()
            page.wait_for_timeout(400)

            after_add = page.locator(".react-grid-item").count()
            if after_add != initial + 1:
                errors.append(f"Add widget: expected {initial + 1} grid items, got {after_add}")

            grid = page.locator(".react-grid-layout")
            first_item = page.locator(".react-grid-item").first
            drag_handle = first_item.locator(".drag-handle").first
            drag_handle.drag_to(grid, force=True, target_position={"x": 120, "y": 80})

            handle = first_item.locator(".react-resizable-handle-se")
            handle.wait_for(state="visible", timeout=10000)
            box = handle.bounding_box()
            if not box:
                errors.append("Resize handle has no bounding box")
            else:
                cx = box["x"] + box["width"] / 2
                cy = box["y"] + box["height"] / 2
                page.mouse.move(cx, cy)
                page.mouse.down()
                page.mouse.move(cx + 60, cy + 40)
                page.mouse.up()

            page.get_by_role("button", name="Save Layout").click()
            page.wait_for_timeout(600)

            saved = page.evaluate("() => localStorage.getItem('mia-home-widgets')")
            if not saved:
                errors.append("mia-home-widgets not in localStorage after Save Layout")

            page.reload(wait_until="domcontentloaded")
            wait_dashboard(page)

            widgets = page.locator(".react-grid-item").count()
            if after_add > 0 and widgets != after_add:
                errors.append(
                    f"Layout not persisting: expected {after_add} widgets after reload, got {widgets}"
                )

            if page_errors:
                errors.append(f"Page JS errors: {page_errors[:5]}")

            bad_console = [c for c in console_errors if not _ignorable_console(c)]
            if bad_console:
                errors.append(f"Console errors: {bad_console[:8]}")

        except PlaywrightError as e:
            errors.append(f"Playwright: {e}")
        except Exception:
            errors.append(f"Exception: {traceback.format_exc()}")
        finally:
            context.close()
            browser.close()

    return errors


def run_loop() -> None:
    cycle = 0
    while True:
        cycle += 1
        print(f"\n🔁 Running test cycle #{cycle}…\n")

        errors = test_ui()

        if errors:
            print("❌ Issues found:", errors)
        else:
            print("✅ All tests passed")

        if not LOOP:
            break

        time.sleep(SLEEP_BETWEEN)


if __name__ == "__main__":
    print(f"Mia debug agent → {URL} (headless={HEADLESS}, loop={LOOP})")
    run_loop()
