"""Offline regression checks. Run python3 tests/p0.py with Chrome and Playwright."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from harness import FAKE_SUPABASE

ROOT = Path(__file__).resolve().parents[1]


def intercept(route):
    url = urlsplit(route.request.url)
    if url.hostname != "app.test":
        return route.abort()
    if url.path == "/vendor/supabase.js":
        return route.fulfill(body=FAKE_SUPABASE, content_type="application/javascript")
    path = (ROOT / url.path.lstrip("/")).resolve()
    if ROOT in path.parents and path.is_file():
        return route.fulfill(path=path)
    return route.abort()


def literature(page):
    # FIPI OGE literature 2026 & 2027, task 5, pp. 14–16.
    page.evaluate("switchExam('litoge');route('screen-entry')")
    field = lambda n: page.locator(f'input[data-criterion="5К{n}"]')
    for n, value in enumerate([1, 2, 1, 0, 1, 0], 1):
        field(n).fill(str(value))
    for k6, locked in [(0, True), (1, False), (2, False)]:
        field(6).fill(str(k6))
        assert all(field(n).is_disabled() == locked for n in (7, 8, 9))
    field(2).fill("1")
    assert field(3).is_disabled() and field(4).is_disabled()
    field(1).fill("0")
    assert all(field(n).is_disabled() for n in range(2, 10))
    field(1).fill("1")
    field(2).fill("2")
    assert field(3).is_enabled() and field(4).is_enabled()
    errors = page.evaluate(r"""() => {
      const row = a => parseImportText('код;дата;5К1;5К2;5К3;5К4;5К5;5К6;5К7;5К8;5К9\nА-1;01.12.2026;'+a.join(';')).rows[0];
      return [[1,2,1,0,1,0,1,1,1],[1,2,1,0,1,1,1,1,1],[1,2,1,0,1,2,1,1,1],
              [0,1,1,0,0,0,0,0,0],[1,1,1,0,1,1,0,0,0]].map(a=>row(a).issues.length);
    }""")
    assert errors == [3, 0, 0, 2, 1], errors
    page.evaluate("""() => {
      const ex=buildExam({id:'work', date:'2026-12-01', essay:{'5К1':1,'5К2':2,'5К3':1,'5К4':0,'5К5':1,'5К6':1,'5К7':1}});
      renderEntry('', ex);
    }""")
    assert field(7).input_value() == "1"
    field(6).fill("0")
    assert field(7).is_disabled() and field(7).input_value() == "0"
    field(6).fill("1")
    assert field(7).is_enabled() and field(7).input_value() == "1"


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("EGE_CHANNEL", "chrome"))
        for test in (literature,):
            page = browser.new_page(service_workers="block")
            page.route("**/*", intercept)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("http://app.test/app.html")
            page.wait_for_selector("#first-class")
            test(page)
            assert not errors, errors
            print("PASS", test.__name__, flush=True)
            page.close()
        browser.close()
