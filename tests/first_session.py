"""EGE_CHANNEL=chrome python3 -B tests/first_session.py — synthetic local journeys."""
import io
import os
import re
import threading
import zipfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from preview import server

out = Path(os.environ["EGE_EVIDENCE"]) if os.getenv("EGE_EVIDENCE") else None
tags = dict(utm_source="vk", utm_medium="paid_social", utm_campaign="pilot_2027",
            utm_content="v01", utm_term="teacher")

def workbook(template, count):
    # Fill the real, downloaded ОГЭ template. No office packages or external files.
    buf = io.BytesIO()
    edited = False
    with zipfile.ZipFile(template) as src, zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as dst:
        for name in src.namelist():
            data = src.read(name)
            if 'worksheets/sheet' in name and 'Математика' in data.decode() and '#максимум' in data.decode():
                xml = data.decode()
                for row in range(4,4+count):
                    for col,val in zip('ABC',[f'9A-{row:02}', '9А', '2026-01-01']):
                        xml=xml.replace(f'<c r="{col}{row}" s="7"/>',
                                        f'<c r="{col}{row}" t="inlineStr"><is><t>{val}</t></is></c>')
                    xml=re.sub(fr'<c r="([A-Z]+{row})" s="6"/>',r'<c r="\1"><v>1</v></c>',xml)
                data=xml.encode()
                edited = True
            dst.writestr(name,data)
    assert edited
    return dict(name='example.xlsx', mimeType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer=buf.getvalue())

def events(p):
    return p.evaluate("JSON.parse(sessionStorage.previewEvents||'[]')")

def check(p, name):
    p.evaluate("document.fonts.ready")
    if name=="demo":
        p.wait_for_selector('#ege-splash',state='detached')
    width=p.viewport_size['width']
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth+1"), (name,width)
    assert not re.search(r'NaN|undefined',p.inner_text("body")),name
    if out:
        p.screenshot(path=out / f"{name}-{width}.png")

def signup(p):
    p.wait_for_selector('#auth-password')
    expect(p.locator('#auth-submit')).to_have_text("Зарегистрироваться")
    p.fill('#auth-email','teacher@example.test')
    p.fill('#auth-password','bad')
    p.check('#consent-offer')
    p.check('#consent-privacy')
    p.click('#auth-submit')
    expect(p.locator('#auth-msg')).to_contain_text('8 символов')
    assert not any(e['name']=='signup_complete' for e in events(p))
    p.fill('#auth-password','Preview123!')
    p.click('#auth-submit')

def manual(p, school):
    p.click('#first-class')
    expect(p.locator('#class-name')).to_be_focused()
    p.keyboard.press("Shift+Tab")
    expect(p.locator('#class-close')).to_be_focused()
    p.fill('#class-name','11А')
    p.click('#class-save')
    p.click('#empty-add')
    p.fill('#quick-count','28' if school else '3')
    p.click('#quick-add')
    p.wait_for_selector('.entry-for')
    assert p.locator('.entry-for').count()==(28 if school else 3)
    check(p,'codes' if school else 'tutor')
    if not school:
        assert p.is_disabled('#add-students')
        p.click('#screen-list details summary')
        p.locator('.note-input').first.fill('Подпись для проверки')
        p.click('#save-notes')
        expect(p.locator('#notes-msg')).to_have_text('Сохранено в этом браузере')
        p.click('#screen-list details summary')
        hint=p.locator('#screen-list [data-local-code]').first
        hint.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
        if p.viewport_size['width']==390:
            hint.tap()
        else:
            hint.hover()
        expect(p.locator('#global-tooltip')).to_have_text('Подпись для проверки')
        assert 'Подпись для проверки' not in str(events(p))
        p.keyboard.press('Escape')
        expect(p.locator('#global-tooltip')).to_be_empty()
    p.locator('.entry-for').first.click()
    assert p.input_value('#entry-student')
    check(p,'entry')
    p.fill('#screen-entry input[data-task="1"]','1')
    p.evaluate("window.__fail='exams:insert'")
    p.click('#entry-save')
    p.click('[data-ans=zero]')
    expect(p.locator('#entry-msg')).to_contain_text('сбой')
    assert not any(e['name']=='first_exam' for e in events(p))
    assert p.input_value('#screen-entry input[data-task="1"]')=='1'
    p.click('#entry-save')
    p.click('[data-ans=zero]')
    p.click('#entry-open-student')
    assert p.evaluate('__db.exams.length')==1

def excel(p):
    p.click('#first-import')
    check(p,'excel')
    with p.expect_file_chooser() as picker:
        p.locator('#drop-zone').press('Enter')
    picker.value.set_files(dict(name='broken.xlsx',mimeType='application/octet-stream',buffer=b'bad'))
    expect(p.locator('#import-result')).to_contain_text('Не получилось')
    with p.expect_download() as download:
        p.click('[data-dl-tpl=oge]')
        p.click('[data-tpl-exam=mathoge]')
    path=download.value.path()
    # Simulate one occupied seat in a different subject.
    p.evaluate("""async()=>{__db.students.push({id:'existing',name:'A-1',exam_type:'ege'}); await reloadData()}""")
    p.set_input_files('#file-input',workbook(path,3))
    expect(p.locator('#do-import')).to_be_disabled()
    expect(p.locator('#import-result')).to_contain_text('свободно 2')
    assert p.evaluate('__db.classes.length')==0
    p.evaluate("async()=>{__db.students=[]; await reloadData()}")
    p.set_input_files('#file-input',workbook(path,2))
    expect(p.locator('#do-import')).to_be_enabled()
    check(p,'preview')
    p.locator('#do-import').evaluate("b=>b.scrollIntoView({block:'center',behavior:'instant'})")
    expect(p.locator('#do-import')).to_be_in_viewport(ratio=1)
    assert p.locator('#import-result').evaluate('el=>el.getBoundingClientRect().right<=innerWidth')
    p.click('#do-import')
    p.click('#import-analysis')
    assert p.evaluate("state.exam!=='ege' && __db.classes[0].exam_type===state.exam && state.students.length===2 && state.students.every(s=>s.classId===state.classes[0].id && s.exams.length===1)")

def journey(p,case):
    p.goto(base+'/?'+ '&'.join(k+'='+v for k,v in tags.items())+('&plan=standard&reset=1' if case=='school' else ''))
    p.wait_for_selector('[data-m=hero-demo]')
    p.click('#agree')
    check(p,'landing')
    expected=['visit']
    if case=='school':
        p.evaluate('''()=>{
            localStorage.setItem("ege-mar-entry-draft",JSON.stringify({exam:"ege",values:{t1:1}}));
            localStorage.setItem("ege-mar-codebook",JSON.stringify({"11А-01":"HiddenTest"}));
        }''')
        p.click('[data-m=hero-demo]')
        p.wait_for_selector('#demo-evidence')
        check(p,'demo')
        expect(p.locator('#screen-list')).not_to_contain_text('11 из 14')
        expect(p.locator('#screen-list .student-card')).to_have_count(14)
        expect(p.locator('#demo-evidence')).to_be_in_viewport()
        expect(p.locator('#screen-list [href="?signup=1"]')).to_be_in_viewport()
        assert 'HiddenTest' not in p.inner_text('body')
        expect(p.locator('#screen-list [data-local-code]')).to_have_count(0)
        p.click('[data-nav=screen-entry]:visible')
        assert not p.input_value('#screen-entry input[data-task="1"]')
        expect(p.locator('#entry-login')).to_be_in_viewport()
        expect(p.locator('#entry-save')).to_have_count(0)
        check(p,'demo-entry')
        help_box=p.locator('#zeroing-help')
        expect(help_box).to_contain_text('К2, К3')
        help_box.locator('summary').press('Enter')
        expect(help_box.locator('p').first).to_be_hidden()
        help_box.locator('summary').press('Space')
        expect(help_box.locator('p').first).to_be_visible()
        p.fill('[data-criterion="К1"]','0')
        for key in ('К2','К3'):
            field=p.locator(f'[data-criterion="{key}"]')
            expect(field).to_be_disabled()
            expect(field).to_have_value('0')
        p.fill('[data-criterion="К1"]','1')
        expect(p.locator('[data-criterion="К2"]')).to_be_enabled()
        p.click('#entry-clear')
        assert p.evaluate("!!localStorage.getItem('ege-mar-entry-draft')")
        p.evaluate("localStorage.removeItem('ege-mar-entry-draft');localStorage.removeItem('ege-mar-codebook')")
        p.click('[data-nav=screen-list]:visible')
        assert p.evaluate('__calls.length')==0
        p.click('#demo-evidence')
        row=p.locator('tr[data-task="12"] [aria-expanded]')
        expect(row).to_be_in_viewport()
        expect(row).to_be_focused()
        expect(row).to_have_attribute('aria-expanded','false')
        check(p,'group')
        row.press('Enter')
        expect(p.locator('#screen-group .task-review')).to_contain_text("спряжение")
        expect(p.locator('#screen-group tr[data-detail]')).not_to_contain_text('11А-')
        row.press('Space')
        expect(row).to_have_attribute('aria-expanded','false')
        p.click('[data-nav=screen-list]:visible')
        p.click('#screen-list [href="?signup=1"]')
        expected.append('demo_view')
    else:
        p.click('a[href*="signup"]:visible')
    signup(p)
    p.wait_for_selector('#first-class')
    check(p,'first')
    expect(p.locator('#first-class')).to_be_in_viewport()
    expected+=['signup_start','signup_requested','signup_complete']
    if case=='excel':
        excel(p)
        expected.append('import_open')
    else:
        if case=='tutor':
            p.click('[data-skip-hints]')
            expect(p.locator('#first-class')).to_be_focused()
        manual(p,case=='school')
        if case=='tutor':
            assert not p.locator('[data-first-hint]').count()
    check(p,'analysis')
    for _ in range(2):
        p.click('#report-btn')
        p.wait_for_selector('#report-text')
        check(p,'report')
        p.keyboard.press('Escape')
    p.click('[data-nav=screen-pricing]:visible')
    check(p,'pricing')
    expected+=['class_created','first_student','first_exam','analysis_view','report_view','pricing_interest']
    assert events(p)==[dict(name=k,tags=tags) for k in expected],events(p)
    assert [c['name'] for c in p.context.cookies()]==['ege_choice']

def edges(p):
    p.goto(base+'/app.html?s=private&utm_source=vk')
    assert events(p)==[]
    p.goto(base+'/app.html?signup=1&utm_source=telegram&utm_content=11A-01&utm_term=ivan&email=private')
    p.click('#agree')
    p.evaluate("sessionStorage.previewMail='1'")
    p.click('[data-stage=oge]')
    signup(p)
    expect(p.locator('#auth-msg')).to_contain_text('Проверьте почту')
    assert [e['name'] for e in events(p)]==['visit','signup_start','signup_requested']
    p.evaluate("sessionStorage.previewLogin='1'")
    p.goto(base+'/app.html?confirmed=1#type=signup')
    p.wait_for_selector('#first-class')
    p.reload()
    p.wait_for_function("state.exam==='oge'")
    p.click('#first-class')
    p.fill('#class-name','11А')
    p.click('#class-save')
    p.click('#empty-add')
    p.fill('#quick-count','28')
    p.click('#quick-add')
    expect(p.locator('#codes-msg')).to_contain_text('Стандарт')
    assert p.evaluate('__db.students.length')==0
    p.click('#codes-plans')
    expect(p.locator('#screen-pricing')).to_contain_text('Стандарт')
    expected=['visit','signup_start','signup_requested','signup_complete','class_created','pricing_interest']
    assert events(p)==[dict(name=k,tags={'utm_source':'telegram'}) for k in expected],events(p)
    p.goto(base+'/?utm_source=vk&utm_content=c20')
    p.get_by_role('button',name=re.compile('^11А-04 ')).click()
    chart=p.locator('svg[viewBox="0 0 640 160"]')
    expect(chart.locator('polyline')).to_have_attribute('points','60,54 230,64 400,51')
    expect(chart.locator('circle').last).to_have_attribute('cy','51')
    expect(chart.locator('text').nth(3)).to_have_text('74–79')
    p.go_back()
    p.click('a[href="#tarify"]:visible')
    assert events(p)[-2:]==[dict(name=n,tags={'utm_source':'vk','utm_content':'c20'}) for n in ('visit','pricing_interest')]

expect.set_options(timeout=12000)
with server() as http, sync_playwright() as pw:
    threading.Thread(target=http.serve_forever,daemon=True).start()
    base='http://127.0.0.1:'+str(http.server_port)
    browser=pw.chromium.launch(channel=os.getenv("EGE_CHANNEL") or None)
    for width in (390,1440):
        for case in ('edges','school','tutor','excel'):
            errors=[]
            p=browser.new_page(viewport=dict(width=width,height=844 if width==390 else 960),
                               is_mobile=width==390,has_touch=width==390,service_workers='block')
            p.set_default_timeout(25000)
            p.on('pageerror',lambda e: errors.append(str(e)))
            p.on('console',lambda m: errors.append(m.text) if m.type=='error' else None)
            def route(r):
                if r.request.url.startswith(base+'/'):
                    return r.continue_()
                errors.append('external request')
                r.abort()
            p.route('**/*',route)
            try:
                edges(p) if case=='edges' else journey(p,case)
                assert not errors, errors
                print('PASS',width,case,flush=True)
            except Exception:
                print(errors,p.url,p.inner_text('body')[:600],events(p))
                if out:
                    p.screenshot(path=out/'failure.png')
                raise
            finally:
                p.close()
    browser.close()
    http.shutdown()
