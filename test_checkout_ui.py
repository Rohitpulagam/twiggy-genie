"""Use a fresh local demo account and stop before checkout."""

import os
import secrets
from playwright.sync_api import sync_playwright

base = os.getenv("BASE_URL", "http://127.0.0.1:8000")
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    for width in (390, 1280):
        page = browser.new_page(viewport={"width": width, "height": 920})
        page.set_default_timeout(15000)
        page.goto(base)
        page.screenshot(path=f"screenshots/signup-{width}.png")
        page.fill("#email", secrets.token_hex(10) + "@example.net")
        page.fill("#pass", "Demo-only-1234")
        page.fill("#budget", "2000")
        page.fill("#address", "Campus")
        page.click("#submit")
        page.wait_for_selector("#account", state="hidden")

        def send(text):
            page.fill("#prompt", text)
            page.press("#prompt", "Enter")
            page.wait_for_function("!document.querySelector('main').inert")

        page.screenshot(path=f"screenshots/home-{width}.png", full_page=True)
        send("Don't add dosa")
        assert page.inner_text("#count") == "0"
        send("Order dosa, idli, lassi")
        assert page.inner_text("#count") == "0"
        send("Order dosa or idli under 400")
        assert page.inner_text("#count") == "0"
        picks = page.locator(".pickDish")
        assert picks.count() == 2 and "Idli" in picks.nth(1).inner_text()
        page.screenshot(path=f"screenshots/choices-{width}.png", full_page=True)
        picks.nth(1).click()
        page.wait_for_function(
            "document.querySelector('#count').textContent==='1' && !document.querySelector('main').inert"
        )
        assert "Idli" in page.locator(".receipt").last.inner_text()
        send("remove idli")
        assert page.inner_text("#count") == "0"
        send("order dosa")
        send("Would doubling it put me over my budget?")
        assert "₹686" in page.inner_text("body") and page.inner_text("#count") == "1"
        page.screenshot(path=f"screenshots/estimate-{width}.png", full_page=True)
        send("make it two")
        assert page.inner_text("#count") == "2"
        send("undo that")
        page.evaluate("window.scrollTo(0,document.body.scrollHeight)")
        assert 0 <= page.locator("#prompt").bounding_box()["y"] < 100
        page.click("#browse")
        page.wait_for_selector("#listing button")
        page.eval_on_selector("#catalog", "e=>e.style.maxHeight='300px'")
        page.eval_on_selector("#catalog", "e=>e.scrollTop=e.scrollHeight")
        assert page.locator("#food").bounding_box()["y"] < 220
        assert page.eval_on_selector("#catalog", "e=>e.scrollTop>0")
        assert page.locator("#food").bounding_box()["y"] > 0
        page.click("#closeCatalog")
        assert page.inner_text("#count") == "1"
        send("remove dosa")
        assert page.inner_text("#count") == "0"
        print("Quote and undo verified", width)
        send("Order 2 dosas and 3 idlis under 2000")
        card = page.locator(".receipt").last.inner_text()
        assert "Dosa" in card and "Idli" in card and page.inner_text("#count") == "5", card
        page.screenshot(path=f"screenshots/basket-{width}.png", full_page=True)
        if width == 390:
            assert page.inner_text("#miniCount") == "5"
            page.click("#jumpCart")
            assert (
                page.locator("#basket").bounding_box()["y"]
                >= page.locator(".dock").bounding_box()["height"]
            )
            page.click("#backChat")
            assert page.evaluate("document.activeElement.id") == "prompt"
        send("no")
        assert page.inner_text("#count") == "5"
        page.close()
        print("Mixed cart and decline verified", width)
    browser.close()
