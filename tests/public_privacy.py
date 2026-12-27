"""Проверка статического выпуска с подменой всех сетевых ответов."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from harness import FAKE_SUPABASE

root = Path(__file__).resolve().parents[1]
errors = []
base = "https://ege-map.ru/"

def serve(route):
    req = route.request
    path = urlsplit(req.url).path
    name = path.lstrip("/") or "index.html"
    file = (root / name).resolve()
    if not req.url.startswith(base) or req.method != "GET" or path.startswith(("/admin", "/measure")):
        errors.append("Unexpected request outside static assets")
        return route.abort()
    if name == "vendor/supabase.js":
        return route.fulfill(body=FAKE_SUPABASE, content_type="application/javascript")
    if root not in file.parents or not file.is_file():
        errors.append(name)
        return route.abort()
    return route.fulfill(path=file)

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel=os.getenv("EGE_CHANNEL", "chrome"))
    p = browser.new_page(viewport={"width":390, "height":844},service_workers="block")
    p.set_default_timeout(60000)
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.route("**/*", serve)
    for page in ("", "app.html?demo=1&", "app.html?"):
        suffix = page or "?"
        p.goto(base + suffix + "utm_source=vk&utm_content=v01")
        if page == "app.html?":
            p.click('[data-nav="screen-account"]:visible')
            p.wait_for_selector("#acc-change-pass")
            assert not p.locator('#acc-admin, a[href^="/admin"]').count()
        settings = p.locator("[data-analytics-settings]")
        settings.wait_for(state="visible")
        assert p.evaluate("typeof window.egeTrack==='undefined' && typeof window.ym==='undefined'")
        assert not p.context.cookies()
        assert p.evaluate("!Object.keys(sessionStorage).some(k=>k.startsWith('ege.funnel'))")
        expect(p.locator("#question")).to_be_hidden()
        settings.click()
        expect(p.locator("#question")).to_have_text("Аналитика отключена")
        expect(p.locator("#agree")).to_have_text("Понятно")
        p.click("#agree")
        expect(settings).to_be_focused()
        assert not p.context.cookies()
        assert not errors, errors
        print("PASS static page",page or "landing")
    p.goto(base + "app.html?legal=privacy")
    p.wait_for_selector("#screen-legal:not(.hidden)")
    expect(p.locator("[data-analytics-settings]")).to_be_hidden()
    assert not errors, errors
    browser.close()
