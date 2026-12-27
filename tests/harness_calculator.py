"""Regression: the shared calculator stays available in every app view.
All teacher data/auth are synthetic; no production requests are made."""
import asyncio, os
from pathlib import Path
from urllib.parse import urlparse
from playwright.async_api import async_playwright
from harness import FAKE_SUPABASE

ROOT = Path(__file__).resolve().parents[1]

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=os.environ.get("EGE_CHROMIUM_PATH") or None,
            channel=os.environ.get("EGE_CHANNEL") or None)
        for mode in ("teacher", "demo", "auth"):
            ctx = await browser.new_context(viewport={"width":1280,"height":900})
            page = await ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            if mode == "auth":
                await page.add_init_script("window.__noSession=true")
            async def serve(route):
                url = urlparse(route.request.url)
                if url.hostname != "app.test":
                    return await route.abort()
                name = url.path.lstrip("/") or "app.html"
                if name == "vendor/supabase.js":
                    return await route.fulfill(body=FAKE_SUPABASE, content_type="application/javascript")
                file = ROOT / name
                if file.is_file():
                    return await route.fulfill(path=file)
                if route.request.resource_type == "image":
                    return await route.fulfill(body="<svg xmlns='http://www.w3.org/2000/svg'/>", content_type="image/svg+xml")
                return await route.fulfill(status=404, body="")
            await page.route("**/*", serve)
            await page.goto("http://app.test/app.html" + ("?demo=1" if mode == "demo" else ""))
            await page.wait_for_function(f"state.mode === '{mode}' && !document.body.hasAttribute('data-booting')")
            button = page.locator("#calc-btn")
            for width in (320,390,768,1280,1536):
                await page.set_viewport_size({"width":width,"height":900})
                await button.wait_for(state="visible")
                await page.wait_for_timeout(100)
                box = await button.bounding_box()
                assert box and box["x"] >= 0 and box["x"] + box["width"] <= width + 1, (mode,width,box)
                # Header controls must not be clipped or overlap.
                controls = await page.locator("header #logo-btn,header #subject-switch,header #main-nav,header #exam-switch,header #calc-btn,header #support-btn,header #signout-btn").evaluate_all(
                    "(els)=>els.filter(e=>getComputedStyle(e).display!=='none'&&e.getBoundingClientRect().width>0).map(e=>({id:e.id,l:e.getBoundingClientRect().left,r:e.getBoundingClientRect().right}))")
                for c in controls:
                    assert 0 <= c["l"] and c["r"] <= width+1, (mode,width,c,controls)
                for i,c in enumerate(controls):
                    for d in controls[i+1:]:
                        assert min(c["r"],d["r"])-max(c["l"],d["l"]) <= 1, (mode,width,c,d)
            await page.set_viewport_size({"width":1280,"height":900})
            if mode != "auth":
                for screen in ("screen-list","screen-group","screen-entry","screen-import","screen-pricing","screen-account","screen-help","screen-legal"):
                    await page.evaluate(f"route('{screen}')")
                    assert await button.is_visible(), (mode,screen)
                    await button.click()
                    await page.locator("#calc-modal").wait_for(state="visible")
                    await page.locator("#calc-close").click()
                    assert await page.locator("#calc-modal").is_hidden()
                await page.evaluate("route('screen-list'); applyExam('ege'); renderChrome()")
            else:
                await page.locator(".stage-btn[data-stage='oge']").click()
            await button.click()
            frame = page.frame_locator("#calc-frame")
            await frame.locator("#cwRes").wait_for()
            src = await page.locator("#calc-frame").get_attribute("src")
            assert "mode=app" in src and ("exam=oge" if mode=="auth" else "exam=ege") in src, (mode,src)
            await frame.locator('[data-k="1"]').click()
            assert (await frame.locator("#cwIn").inner_text()).strip() == "1"
            await page.locator("#calc-close").click()
            assert await page.locator("#calc-modal").is_hidden()
            assert await button.evaluate("el=>document.activeElement===el")
            if mode != "auth":
                # In each subject the widget must receive the current exam family,
                # not the exam selected on the login screen.
                for exam in await page.evaluate("Object.keys(EXAMS)"):
                    await page.evaluate(f"applyExam('{exam}');renderChrome()")
                    await button.click()
                    expected = await page.evaluate("[EXAM_FAMILY[state.exam],state.subject]")
                    src = await page.locator("#calc-frame").get_attribute("src")
                    assert f"exam={expected[0]}" in src and f"subj={expected[1]}" in src,(mode,exam,src)
                    await page.locator("#calc-close").click()
            assert not errors, (mode,errors)
            print(f"PASS {mode}: 5 widths, modal/score/focus" + (", 8 screens and all exam profiles" if mode!="auth" else ""))
            await ctx.close()
        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
