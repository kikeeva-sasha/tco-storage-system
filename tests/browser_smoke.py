"""Проверка локального интерфейса в Edge без отправки данных вовне."""

import os
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport={"width": 1366, "height": 920}, locale="ru-RU")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(30000)
    page.goto(os.getenv("TCO_TEST_URL", "http://127.0.0.1:8017"))
    page.screenshot(path="screenshots/login.png")
    page.fill("[name=username]", "admin")
    page.fill("[name=password]", "Admin2026!")
    page.click("#sign")
    try:
        page.wait_for_selector("#trend .main-svg")
        page.screenshot(path="screenshots/home.png", full_page=True)
        for name in ["list", "files", "users", "settings", "log", "about", "home"]:
            page.click(f'[data-action="nav:{name}"]')
            page.wait_for_timeout(450)
            print(name, page.locator("main h1").inner_text())
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(500)
        print("mobile", page.evaluate("document.body.scrollWidth"))
        page.screenshot(path="screenshots/mobile.png")
        assert page.evaluate("document.body.scrollWidth") == 390
        page.set_viewport_size({"width": 1366, "height": 920})
        page.click('[data-action="new"]')
        page.fill("dialog input[name=name]", "Проверка из браузера")
        page.click("dialog .primary")
        page.wait_for_selector('main h2:text-is("Проверка из браузера")')
        for variant in ["local", "cloud"]:
            page.click(f'[data-action="{variant}"]')
            page.click("dialog .primary")
            page.wait_for_selector("dialog", state="hidden")
            page.wait_for_selector(f'[data-action="{variant}"]:text-is("Изменить")')
        page.click('[data-action="run"]')
        page.wait_for_selector("#trend .main-svg")
        assert "158" in page.locator(".best .value").inner_text()
        with page.expect_download() as download:
            page.click("a[download],a[href$='/export']")
        assert download.value.suggested_filename.endswith(".json")
        page.click('[data-action="nav:list"]')
        page.once("dialog", lambda box: box.accept())
        page.locator("tr").filter(has_text="Проверка из браузера").first.locator(
            ".danger"
        ).click()
        page.wait_for_selector('tr:has-text("Проверка из браузера")', state="hidden")
        page.click("#exit")
        page.wait_for_selector("#login")
        assert not errors
    finally:
        print(errors, page.locator("#toast").text_content())
        browser.close()
