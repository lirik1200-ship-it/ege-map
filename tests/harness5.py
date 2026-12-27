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
    b = p.chromium.launch(channel=os.getenv('EGE_CHANNEL') or None); page = b.new_page(viewport={'width': 1280, 'height': 900}); errors = []; asked = []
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

    # 2а. Пустые клетки при импорте: приложение спрашивает, ответ меняет сохранение; полная работа из того же файла не меняется
    imp = """([d,gap])=>{const t=examImportSpec(state.exam).tasks;route('screen-import');
      const row=(c,g)=>['11Б-'+c,'11Б',d,...t.map((_,i)=>g&&i<3?'':1)].join(';');
      renderImportPreview(parseImportText([['код','класс','дата',...t].join(';'),row('01',0),row('02',gap)].join('\\n')),'11Б.csv')}"""
    saved = "d=>window.__db.exams.filter(e=>e.exam_date===d).map(e=>[Boolean(e.results._set),e.results['1']??null,e.results['4']])"
    page.evaluate("switchExam('physege')"); n0 = page.evaluate("window.__db.exams.length")
    page.evaluate(imp, ['21.12.2026', 1]); assert '3 пустые клетки' in page.inner_text('#import-result')
    page.click('#do-import'); page.wait_for_timeout(200)
    ask = page.inner_text('[role=dialog]:has([data-ans])'); assert 'в 1 работе (строка 3)' in ask, ask
    page.click('[data-ans=""]'); page.wait_for_timeout(200)
    assert page.evaluate("window.__db.exams.length") == n0 and page.locator('#do-import').is_enabled() and page.locator('[data-ans]').count() == 0
    page.click('#do-import'); page.click('[data-ans=zero]'); page.wait_for_timeout(500)
    assert 'Импортировано 2' in page.inner_text('#import-msg')
    assert page.evaluate(saved, '2026-12-21') == [[False, 1, 1], [False, 0, 1]], page.evaluate(saved, '2026-12-21')
    page.evaluate(imp, ['22.12.2026', 1]); page.click('#do-import'); page.click('[data-ans=set]'); page.wait_for_timeout(500)
    assert page.evaluate(saved, '2026-12-22') == [[False, 1, 1], [True, None, 1]], page.evaluate(saved, '2026-12-22')
    shown = page.evaluate("state.students.find(s=>s.code==='11Б-02').exams.map(e=>[e.key,Boolean(e.isSet),e.secondary===null])")
    assert ['2026-12-21', False, False] in shown and ['2026-12-22', True, True] in shown, shown
    page.evaluate(imp, ['23.12.2026', 0]); page.click('#do-import'); page.wait_for_timeout(400)   # пустых клеток нет, вопроса тоже нет
    assert page.locator('[data-ans]').count() == 0 and len(page.evaluate(saved, '2026-12-23')) == 2
    # Число пустых клеток во всех экзаменах то же, что в форме ручного ввода; обнулённые критерии не считаются
    for ex in page.evaluate("Object.keys(EXAMS)"):
        r = page.evaluate("""ex=>{switchExam(ex);route('screen-entry');const n=document.querySelectorAll('#screen-entry input[data-task],#screen-entry input[data-criterion]').length;
          const sp=examImportSpec(ex),x=parseImportText(`код;дата;${sp.tasks[0]||sp.crit[0]}\\nА-1;20.12.2026;${sp.tasks.length?1:sp.maxC(sp.crit[0])}`);return [n-1,x.rows[0].emptyCount]}""", ex)
        assert r[0] == r[1] > 0, (ex, r)
    lock = page.evaluate("""()=>{switchExam('ege');const t=examImportSpec('ege').tasks;const f=k=>{const r=parseImportText(`код;дата;${t[0]};К1\\nА-1;20.12.2026;1;${k}`).rows[0];return [r.empty.criteria,r.essay['К2']??null]};return [f(1),f(0)]}""")
    assert 'К2' in lock[0][0] and lock[0][1] is None and not {'К2', 'К3'} & set(lock[1][0]) and lock[1][1] == 0, lock
    page.evaluate("switchExam('physege')")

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
