"""Optional browser check: injected API content must render as text, never run.

Not part of `make gate` (it needs a running API and Playwright). To run:

    pip install playwright && python -m playwright install chromium
    make -C server run &                 # serves the site on :8001 with the seeded data
    # plant a payload first, e.g.:
    #   sqlite3 server/data/travel.db "update trips set title='<img src=x onerror=\"window.__xss=1\">Injected' limit 1"
    python client/tests/xss_browser_check.py

Expected: payload_executed False, injected_img_elements 0, payload_visible_as_text True.
"""
import asyncio
from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8001/"

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        await pg.goto(BASE, wait_until="networkidle")
        await pg.wait_for_timeout(1500)
        executed = await pg.evaluate("window.__xss === 1")
        injected_img = await pg.evaluate("document.querySelectorAll('img[onerror]').length")
        shows_text = await pg.evaluate("document.body.innerText.includes('<img src=x')")
        cards = await pg.evaluate("document.querySelectorAll('.trip-card').length")
        print({"cards": cards, "payload_executed": executed, "injected_img_elements": injected_img,
               "payload_visible_as_text": shows_text, "page_errors": errors[:3]})
        await pg.locator('.trip-card').first.scroll_into_view_if_needed()
        await pg.wait_for_timeout(600)
        await pg.screenshot(path="/tmp/xss-cards.png")
        await b.close()
asyncio.run(main())
