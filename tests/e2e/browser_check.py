"""Manual browser check (needs Chrome + network). Not collected by pytest.

    uv run fastapi dev app/main.py   # add a couple of feeds first
    uv run --no-project --with playwright python -I tests/e2e/browser_check.py http://127.0.0.1:8000
"""

import sys

# Playwright is supplied per-run via `uv run --no-project --with playwright`, so it is
# deliberately not a project dependency and pyright should not expect it in .venv.
# pyright: reportMissingImports=false
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
failures = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.goto(BASE + "/")
    rows = page.locator(".row")
    check(rows.count() >= 3, f"at least 3 rows ({rows.count()})")

    longest = 0
    for i in range(3):
        title = rows.nth(i).locator(".row-title").inner_text()
        rows.nth(i).click()
        page.wait_for_timeout(500)
        reader = page.locator("#reader")
        check(reader.count() == 1, f"click {i}: #reader still exists")
        shown = reader.locator("h1").inner_text()
        check(shown == title, f"click {i}: shows {title!r}")
        dims = reader.evaluate(
            "e => ({c: e.clientHeight, s: e.scrollHeight, o: getComputedStyle(e).overflowY})"
        )
        check(dims["o"] == "auto", f"click {i}: reader scrolls (overflow={dims['o']})")
        longest = max(longest, dims["s"] - dims["c"])
    # The first rows may be short (e.g. comics); keep going until a long article.
    for i in range(3, min(rows.count(), 15)):
        if longest > 0:
            break
        rows.nth(i).click()
        page.wait_for_timeout(500)
        longest = page.locator("#reader").evaluate("e => e.scrollHeight - e.clientHeight")
    if longest > 0:
        reader = page.locator("#reader")
        reader.evaluate("e => e.scrollTo(0, e.scrollHeight)")
        at_end = reader.evaluate("e => Math.ceil(e.scrollTop + e.clientHeight) >= e.scrollHeight")
        check(at_end, f"long article scrolls to its end ({longest}px of overflow)")
    else:
        print("SKIP no article long enough to test scrolling")

    for n in (1, 2):
        page.locator("#sidebar button", has_text="Refresh").click()
        page.wait_for_selector("#toast .toast-msg", timeout=30000)
        check(page.locator("#toast").count() == 1, f"refresh {n}: #toast intact with message")
        page.evaluate("document.getElementById('toast').innerHTML = ''")

    for n in (1, 2):
        page.fill("#sidebar input[name=url]", "")
        page.locator("#sidebar .add-form button").click()
        page.fill("#sidebar input[name=url]", "https://nonexistent.invalid/")
        page.locator("#sidebar .add-form button").click()
        page.wait_for_selector("#add-result .error", timeout=30000)
        check(page.locator("#add-result").count() == 1, f"add {n}: #add-result intact")
        page.evaluate("document.getElementById('add-result').innerHTML = ''")

    browser.close()

print(f"\n{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
