from playwright.sync_api import sync_playwright
import os
import secrets

base = os.getenv("BASE_URL", "http://127.0.0.1:8000")
with sync_playwright() as p:
    if not os.path.isfile(os.getenv("CHROME_BIN") or p.chromium.executable_path):
        raise SystemExit(
            "Chromium missing. Run python -m playwright install --with-deps chromium or export CHROME_BIN=/path/to/chrome"
        )
    browser = p.chromium.launch(executable_path=os.getenv("CHROME_BIN"), args=["--disable-gpu"])
    for w in [390, 1366, 375, 768, 1280, 1440]:
        page = browser.new_page(viewport={"width": w, "height": 850})
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(base)
        click = page.click

        def send(t):
            page.fill("#prompt", t)
            page.press("#prompt", "Enter")
            page.wait_for_function("!document.querySelector('main').inert")

        name = secrets.token_hex(6) + "@example.net"

        def auth():
            page.fill("#email", name)
            page.fill("#pass", "demo-user-pass")

        auth()
        page.fill("#budget", "5000")
        page.fill("#address", "Campus")
        click("#submit")
        page.wait_for_selector("#account", state="hidden")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        click("#profile")
        click("#toggle")
        click("#profile")
        click("#submit")
        page.wait_for_selector("#account", state="hidden")
        click("#browse")
        page.fill("#food", "dosa")
        click("#filter button")
        page.locator("#listing button").first.click()
        page.wait_for_selector("#listing button:nth-child(2)")
        click("#listing button:first-child")
        page.wait_for_selector("#listing button span")
        click("#closeCatalog")
        click("#browse")
        page.locator("#listing button").first.click()
        click("#listing button:nth-child(2)")
        page.wait_for_selector("#catalog", state="hidden")
        page.wait_for_function("document.querySelector('#count').textContent==='1'")
        click("#items button:first-of-type")
        page.wait_for_function("document.querySelector('#count').textContent==='0'")
        send("compare dosa options under 400")
        assert page.inner_text("#count") == "0"
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.screenshot(path=f"screenshots/options-{w}.png", full_page=True)
        click(".pickDish:nth-of-type(2)")
        page.wait_for_function("!document.querySelector('main').inert")
        assert page.inner_text("#count") == "1"
        click("#items button:first-of-type")
        page.wait_for_function("document.querySelector('#count').textContent==='0'")
        send("paneer")
        page.wait_for_selector(".receipt")
        page.wait_for_selector("#items button")
        send("make it two")
        assert page.inner_text("#count") == "2"
        click("#items button:last-child")
        page.wait_for_function("document.querySelector('#count').textContent==='3'")
        click("#items button:first-of-type")
        page.wait_for_function("document.querySelector('#count').textContent==='2'")
        click("#preview")
        page.wait_for_function("!document.querySelector('main').inert")
        page.get_by_role("button", name="No", exact=True).last.click()
        page.wait_for_function("!document.querySelector('main').inert")
        click("#share")
        page.wait_for_selector("#link")
        guest = browser.new_page()
        guest.goto(page.input_value("#link"))
        guest.wait_for_selector("option", state="attached")
        guest.wait_for_function("document.querySelector('#options').value!==''")
        guest.click("#contribute")
        guest.wait_for_selector("text=Added to the shared cart.")
        guest.close()
        page.wait_for_function("document.querySelector('#count').textContent==='3'")
        click("#stop")
        click("#preview")
        page.wait_for_function("!document.querySelector('main').inert")
        page.get_by_role("button", name="Yes", exact=True).last.click()
        page.wait_for_function("!document.querySelector('main').inert")
        page.screenshot(path=f"screenshots/tracking-{w}.png", full_page=True)
        click("#orders button")
        page.wait_for_selector("#orders >> text=CANCELLED")
        click("#logout")
        page.wait_for_selector("#account")
        click("#toggle")
        auth()
        click("#submit")
        page.wait_for_selector("#orders >> text=CANCELLED")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        click("#mic")
        click("#silence")
        click("#speak")
        click("#speak")
        page.fill("#prompt", "something nice")
        click("#chat .hot")
        page.wait_for_selector("text=What dish or cuisine would you like?")
        for button in page.locator("#ideas button").all():
            button.click()
            page.wait_for_function("!document.querySelector('main').inert")
        assert not errors, errors
        print("Browser passed", w)
        page.close()
    browser.close()
