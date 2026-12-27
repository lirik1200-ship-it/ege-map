# Импорт из Excel (класс создаётся в выбранном экзамене, номера строк как в таблице) и окно видеоподсказки.
import base64, json, os, re, zipfile
from playwright.sync_api import sync_playwright
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
HTML = open(R + '/app.html', encoding='utf-8').read()
src = open(R + '/tests/harness.py', encoding='utf-8').read()
FAKE = re.search(r'FAKE_SUPABASE = r"""([\s\S]*?)"""', src).group(1).replace(
    "plan:'free', plan_expires_at:null, plan_base_limit:null", "plan:'standard', plan_expires_at:'2027-06-30T20:59:59Z', plan_base_limit:30")
CHART = re.search(r'CHART_STUB = "(.*)"\n', src).group(1).replace('\\"', '"')

with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(viewport={'width': 1280, 'height': 900}); errors = []; asked = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    def route(r):
        u = r.request.url
        if u == 'http://app.test/': return r.fulfill(body=HTML, content_type='text/html')
        if u.endswith('/vendor/tailwind.js'): return r.fulfill(body='window.tailwind={};', content_type='application/javascript')
        if 'chart.umd' in u or 'chart.js' in u: return r.fulfill(body=CHART, content_type='application/javascript')
        if u.endswith('/vendor/supabase.js'): return r.fulfill(body=FAKE, content_type='application/javascript')
        if '/video/' in u: asked.append(u.split('/')[-1])
        return r.fulfill(body='', content_type='text/css' if '/fonts/' in u else 'application/octet-stream')
    page.route('**/*', route); page.goto('http://app.test/'); page.wait_for_timeout(900)

    # 1. Импорт по физике: класс должен появиться в физике, второй файл того же класса тоже сохраняется
    for date, codes in (('19.12.2026', ('01', '02')), ('20.12.2026', ('01', '03'))):
        page.evaluate("switchExam('physege');route('screen-import')")
        page.evaluate("""([date,codes])=>{const t=examImportSpec(state.exam).tasks;
          const text=[['код','класс','дата',...t].join(';'),...codes.map(c=>['11Б-'+c,'11Б',date,...t.map(()=>1)].join(';'))].join('\\n');
          renderImportPreview(parseImportText(text),'11Б.csv')}""", [date, codes])
        page.click('#do-import'); page.wait_for_timeout(500)
        msg = page.inner_text('#import-msg'); assert 'Импортировано 2' in msg, msg
        page.wait_for_timeout(1700)
    cls = page.evaluate("window.__db.classes.map(c=>c.name+' '+c.exam_type)")
    assert cls == ['11Б physege'], cls
    assert page.evaluate("state.students.length===3&&state.students.every(s=>s.classId===state.classes[0].id)"), page.evaluate("JSON.stringify(state.students.map(s=>[s.code,s.classId]))")

    # 2. Номера строк: в шаблоне строка «#максимум» третья, баллы начинаются с четвёртой
    nums = page.evaluate("""async()=>{const it=(await xlsxReadBook(await xlsxTemplateBlob(state.exam).arrayBuffer())).find(i=>i.examId===state.exam);
      const head=it.text.split('\\n')[0], n=examImportSpec(state.exam).tasks.length;
      const text=head+'\\n#максимум\\n11Б-09;11Б;19.12.2026;'+Array(n).fill(1).join(';');
      return {nums:it.nums,line:parseImportText(text,[3,4]).rows[0].line}}""")
    assert nums == {'nums': [3], 'line': 4}, nums

    # 3. Видеоподсказка: ролик не запрашивается заранее, окно открывается, закрывается, приглашение больше не показывается
    page.evaluate("route('screen-import')"); assert page.locator('[data-tip-hint]').count() == 1 and not asked, asked
    page.click('[data-tip-hint] [data-tip]'); page.wait_for_timeout(200)
    assert page.locator('[role=dialog][aria-labelledby=tip-title] video').count() == 1 and asked, asked
    assert page.locator('[data-tip-hint]').count() == 0
    page.keyboard.press('Escape'); assert page.locator('#tip-title').count() == 0
    assert page.evaluate("document.activeElement.dataset.tip") == 'importExcel'
    page.click('button[data-tip=importExcel]'); page.click('[data-tip-close]'); assert page.locator('#tip-title').count() == 0
    page.click('button[data-tip=importExcel]'); page.click('[data-tip-help]'); assert page.evaluate("state.screen") == 'screen-help'
    page.evaluate("route('screen-import')"); assert page.locator('[data-tip-hint]').count() == 0

    # 4. Шаблон: после нажатия выбирается предмет, в файле один лист, и приложение узнаёт по нему экзамен
    for fam in ('ege', 'oge'):
        page.click(f'[data-dl-tpl={fam}]'); ids = page.evaluate("f=>familyExamIds(f)", fam)
        assert page.locator('[data-tpl-exam]').count() == len(ids) == 8, ids
        page.keyboard.press('Escape'); assert page.locator('#tpl-title').count() == 0
        for i in ids:
            page.wait_for_timeout(130)   # Chrome пропускает не больше 10 скачиваний в секунду
            page.click(f'[data-dl-tpl={fam}]')
            with page.expect_download() as d: page.click(f'[data-tpl-exam={i}]')
            z = zipfile.ZipFile(d.value.path()); assert z.testzip() is None
            names = re.findall('<sheet name="([^"]+)"', z.read('xl/workbook.xml').decode())
            assert len(names) == 1 and [n for n in z.namelist() if 'worksheets/' in n] == ['xl/worksheets/sheet1.xml'], (i, names)
            assert z.read('[Content_Types].xml').decode().count('/xl/worksheets/') == 1
            got = page.evaluate("async b=>(await xlsxReadBook(Uint8Array.from(atob(b),c=>c.charCodeAt(0)).buffer)).map(x=>[x.examId,x.count])", base64.b64encode(open(d.value.path(), 'rb').read()).decode())
            assert got == [[i, 0]], (i, got)
            assert page.locator('#tpl-title').count() == 0 and d.value.suggested_filename.endswith(('_ЕГЭ.xlsx', '_ОГЭ.xlsx')), d.value.suggested_filename

    # 5. Все 12 подсказок: кнопка стоит на своём экране, окно открывается, файл ролика и обложка лежат в video/
    page.evaluate("switchExam('physege');route('screen-list')"); page.wait_for_timeout(200)
    places = {'importExcel': "route('screen-import')", 'blanks': "route('screen-entry')", 'kinds': "route('screen-entry')", 'comment': "route('screen-entry')",
              'codes': "route('screen-list')", 'share': "route('screen-list')", 'zones': "route('screen-group')", 'excel': "route('screen-group')",
              'remove': "openStudent(state.students.find(s=>s.exams.length>1).id)", 'chart': "openStudent(state.students.find(s=>s.exams.length>1).id)",
              'files': "openStudent(state.students.find(s=>s.exams.length>1).id);document.querySelector('#report-btn').click()", 'locks': "switchExam('ege');route('screen-entry')"}
    tips = page.evaluate("Object.fromEntries(Object.entries(TIPS).map(([k,t])=>[k,t.file]))"); assert set(tips) == set(places), set(tips) ^ set(places)
    for t, go in places.items():
        page.evaluate(go); page.wait_for_timeout(250); btn = page.locator(f'button[data-tip={t}]:not([data-tip-hint] *)')
        assert btn.count() == 1, (t, btn.count())
        btn.click(); assert page.locator('#tip-title').inner_text() == page.evaluate("k=>TIPS[k].title", t), t
        if t == 'codes': assert not page.evaluate("document.querySelector('#screen-list details').open")
        page.click('[data-tip-close]'); assert page.locator('#tip-title').count() == 0, t
        for ext in ('mp4', 'jpg'): assert os.path.getsize(f'{R}/video/{tips[t]}.{ext}') > 5000, (t, ext)
        if t == 'files':
            btn.click(); page.click('[data-tip-help]'); assert page.evaluate("state.screen") == 'screen-help' and page.locator('#report-text').count() == 0
    assert not errors, errors
    print(json.dumps({'ok': True, 'classes': cls, 'nums': nums, 'video': len(asked), 'tips': len(tips)}, ensure_ascii=False)); b.close()
