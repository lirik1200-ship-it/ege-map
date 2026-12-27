"""Локальные проверки без обращения к Supabase. EGE_BROWSER задаёт путь к Chrome."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
src = (root / "tests/harness.py").read_text()
fake = src.split('FAKE_SUPABASE = r"""')[1].split('"""')[0]
seed = src.split('SEED = """')[1].split('"""')[0]
out = Path(os.environ["EGE_EVIDENCE"]) if os.getenv("EGE_EVIDENCE") else None
errors = []

def route(r):
    url = r.request.url.split('?')[0]
    if not url.startswith('http://app.test/'):
        return r.abort()
    name = url[16:] or 'app.html'
    if name == 'vendor/supabase.js':
        return r.fulfill(body=fake, content_type='application/javascript')
    path = (root / name).resolve()
    if root in path.parents and path.is_file():
        return r.fulfill(path=path)
    return r.abort()

def shot(name):
    if out:
        p.screenshot(path=out / (name+'.png'))

def dialog(opener, text, close, pdf):
    p.click('#'+opener)
    assert ev('document.activeElement.id') == text
    p.keyboard.press('Shift+Tab')
    assert ev('document.activeElement.id') == close
    p.keyboard.press('Tab')
    assert ev('document.activeElement.id') == text
    if out:
        with p.expect_download(timeout=60000) as dl:
            p.click('#'+pdf)
        dl.value.save_as(out / (pdf+'.pdf'))
    p.keyboard.press('Escape')
    p.wait_for_function('document.activeElement.id === "'+opener+'"')

with sync_playwright() as pw:
    path = os.getenv('EGE_BROWSER')
    b = pw.chromium.launch(**({'executable_path':path} if path else {'channel':'chrome'}))
    p = b.new_page(viewport={'width':1440,'height':960})
    p.set_default_timeout(12000)
    p.route('**/*',route)
    p.on('pageerror',lambda e: errors.append(str(e)))
    p.goto('http://app.test/')
    ev = p.evaluate
    p.wait_for_selector('#first-class')
    print("browser", b.version)
    stats = ev("""()=>{
      let result={whole:0, halves:0, forecasts:0};
      for(const [key,exam] of Object.entries(EXAMS)){
        applyExam(key);
        const essay={}, scores={};
        for(const c of CRITERIA_KEYS) essay[c]=ESSAY_CRITERIA[c].max;
        for(const n of KNOWN_TASKS)if(!EGE_TOPICS[n].derived)scores[n]=maxScoreFor(n);
        const full=buildExam({date:'2026-10-10',results:scores,essay});
        if(full.primary!==MAX_PRIMARY||full.secondary!==exam.scoreMax)throw Error(key);
        for(let i=0;i<=MAX_PRIMARY;i++){
          const convert=v=>toSecondary(v,essay,scores);
          if(convert(i)!==exam.score(i,essay,scores).value)throw Error(key+' integer '+i);
          result.whole++;
          if(i<MAX_PRIMARY){
            if(!(convert(i)<=convert(i+.5)&&convert(i+.5)<=convert(i+1)))throw Error(key+' half '+i);
            result.halves++;
          }
          for(const values of [[i],[0,i],[0,i,i],[i,i,i],[i,0,i],[MAX_PRIMARY,i,0]]){
            const f=forecast({exams:values.map(primary=>({primary,secondary:convert(primary),essay,scores}))},[]);
            if(!(f.lowPrimary<=f.basePrimary&&f.basePrimary<=f.highPrimary&&
                 f.lowSecondary<=f.baseSecondary&&f.baseSecondary<=f.highSecondary&&
                 f.highSecondary===convert(f.highPrimary)&&f.lowSecondary===convert(f.lowPrimary)))
              throw Error(key+' '+values);
            result.forecasts++;
          }
        }
      }
      applyExam('litoge');
      const f=forecast({exams:[{primary:26,secondary:4}]},[]);
      result.lit=[f.lowPrimary,f.highPrimary,f.lowSecondary,f.highSecondary];
      applyExam('ege');return result
    }""")
    print(stats)
    assert stats['lit']==[24,28,3,4]
    ev('''()=>{applyExam('litoge');let student={code:"9Б-04",id:"demo",exam:"litoge",exams:[{key:"2026-01-03",fullLabel:"03.01.2026",label:"03.01",primary:26,secondary:4,scoreText:"4",scores:{},essay:{},chart:26}]};let f=forecast(student,[]);if(!forecastMarkup(f).includes('24–28')||!forecastMarkup(f).includes('3–4'))throw Error("litoge text");applyExam("ege")}''')
    ev(seed)
    ev('reloadData()')
    ev("applyExamScope();route('screen-list')")
    # Расшифровка хранится в браузере учителя, в том числе для другого предмета.
    ev("""async()=>{__db.students.push({id:'other',name:'9А-01',exam_type:'litoge'});
        await reloadData(); codebook.update({other:'Другая запись'});}""")
    p.click('#screen-list details summary')
    name='Тест <b>Анна</b>'
    code=ev('state.students[0].code')
    p.fill(f'[data-note="{code}"]',name)
    p.click('#save-notes')
    assert ev("codebook.backup().notes.other")=='Другая запись'
    assert not ev("codebook.read()['9А-01']")
    assert name not in ev('JSON.stringify(__calls)')
    tip=p.locator('#global-tooltip')
    def check_name(target):
        target.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
        target.hover()
        p.wait_for_selector('#global-tooltip.code-hint.is-visible')
        assert tip.text_content()==name and not tip.locator('b').count()
        assert target.get_attribute('aria-describedby')=='global-tooltip'
        p.mouse.move(1,1)
        assert not tip.text_content()
        target.focus()
        assert tip.text_content()==name
        p.keyboard.press('Escape')
        assert not tip.text_content()
    check_name(p.locator('#screen-list [data-student-head] [data-local-code]'))
    ev("route('screen-group')")
    assert p.locator('#screen-group thead [data-local-code]').count()==1
    check_name(p.locator('#screen-group thead [data-local-code]'))
    ev("openStudent(state.students[0].id)")
    check_name(p.locator('#screen-student h1 [data-local-code]'))
    ev("renderDashboard(state.students[0],true)")
    assert not p.locator('#screen-student [data-local-code]').count()
    assert name not in p.inner_text('#screen-student')
    ev("route('screen-list')")
    p.click('#screen-list details summary')
    p.fill(f'[data-note="{code}"]','')
    p.click('#save-notes')
    assert not p.locator('#screen-list [data-local-code]').count()
    ev("route('screen-group')")
    assert not p.locator('#screen-group [data-local-code]').count()
    print('Local code hints, keyboard, removal and read-only views OK')
    btn=p.locator('tr.row-open button[aria-expanded]').first
    btn.press('Enter')
    assert btn.get_attribute('aria-expanded')=='true'
    btn.press('Space')
    assert btn.get_attribute('aria-expanded')=='false'
    dialog('group-report-btn','gr-text','gr-close','gr-pdf')
    print('group keyboard + dialog OK')
    ev('openStudent(state.students[0].id)')
    dialog('report-btn','report-text','close-report','dl-pdf')
    print('student dialog OK')
    ev("route('screen-entry')")
    student=ev("state.students[0].id")
    p.select_option('#entry-student',value=student)
    p.fill('#entry-date','2026-01-03')
    p.locator('input[data-task]').first.fill('1')
    p.click('#comment-toggle')
    p.fill('#entry-comment','Проверить пример <А>')
    p.click('#entry-save')
    p.click('[data-ans=set]')
    p.wait_for_selector('#entry-open-student')
    assert ev('__db.exams.length')==61
    assert ev("__calls.filter(x=>x.fn?.endsWith('-notify')&&x.body.text.includes('Проверить пример &lt;А&gt;')).length")==2
    p.click('#entry-open-student')
    # Эта работа может быть раньше остальных, проверяем загруженную историю.
    assert ev("state.students.flatMap(s=>s.exams).some(e=>e.comment==='Проверить пример <А>')")
    ev("route('screen-entry')")
    p.select_option('#entry-student',value=student)
    p.fill('#entry-date','2026-01-03')
    for yes in (False,True):
        prompts=[]
        def answer(d):
            prompts.append(d.message)
            d.accept() if yes else d.dismiss()
        p.once('dialog',answer)
        p.locator('input[data-task]').first.fill('0')
        p.click('#entry-save')
        if p.locator('[data-ans=set]').count():
            p.click('[data-ans=set]')
        p.wait_for_timeout(350)
        assert prompts and 'комментарий' in prompts[0], prompts
        assert ev('__db.exams.length')==61
        assert ev('__db.exams.at(-1).results[1]')==(0 if yes else 1)
        if not yes: assert p.locator('input[data-task]').first.input_value()=='0'
    print('comment, VK + Telegram payload, cancel and confirm OK')
    ev("route('screen-entry')")
    p.select_option('#entry-student',value=student)
    p.fill('#entry-date','2026-01-04')
    p.locator('input[data-task]').first.fill('1')
    ev("()=>{window.reloadData=async()=>{throw new Error('test network error')}}")
    p.click('#entry-save')
    if p.locator('[data-ans=set]').count():
        p.click('[data-ans=set]')
    p.wait_for_function("document.querySelector('#entry-msg').textContent.includes('Пробник сохранён')")
    assert p.is_disabled('#entry-save') and ev('__db.exams.length')==62
    shot('saved-on-error')
    print('post-write reload failure OK')
    p.goto('http://app.test/app.html?demo=1')
    p.wait_for_selector('#screen-list:not(.hidden)')
    assert p.locator('#screen-list .student-card').count()==14
    assert 'вымышленных' not in p.inner_text('body')
    assert p.locator('#demo-evidence').is_visible()
    shot('demo')
    for exam in ev("Object.keys(EXAMS)"):
        ev("key=>{switchExam(key); route('screen-list')}",exam)
        assert p.locator('#screen-list .student-card').count()==14, exam
        assert 'вымышленных' not in p.inner_text('#screen-list')
        ev("route('screen-group')")
        group=p.inner_text('#screen-group')
        for caption in ('от слабейшей', 'ориентир приложения', '· разброс', 'Ноль баллов'):
            assert caption not in group, (exam,caption)
        p.locator('tr.row-open button[aria-expanded]').first.press('Enter')
        assert p.inner_text('#screen-group .task-review').strip()
        assert 'Ноль баллов' not in p.inner_text('#screen-group')
        ev("route('screen-entry')")
        assert p.locator('[data-entry-mode] span:first-child').all_text_contents()==['Полный вариант','Набор заданий']
        assert p.locator('#entry-login').is_visible() and not p.locator('#entry-save').count()
        for mode in ('set','full'):
            p.locator(f'[data-entry-mode={mode}]').press('Enter')
            assert p.locator('#entry-secondary-row').is_visible()==(mode=='full')
        hint=ev('zeroingHint()')
        assert p.locator('#zeroing-help').is_visible()==bool(hint)
        if hint:
            assert hint['names'] in p.inner_text('#zeroing-help')
            p.fill(f'[data-criterion="{hint["trigger"]}"]','0')
            assert p.locator('#screen-entry [data-criterion]:disabled').count()>0, exam
    print('Public demo, class, entry modes and criteria OK')
    for file,needle in [('index.html','Тарифы'),('parents.html','/stop'),('report-sample.html','150 слов')]:
        p.goto('http://app.test/'+file)
        p.wait_for_function("s=>document.body.innerText.includes(s)",arg=needle)
        assert '31 октября' not in p.inner_text('body')
        assert 'К2 не даёт' not in p.inner_text('body')
        if file=='index.html':
            p.get_by_text('Платите за места',exact=False).first.scroll_into_view_if_needed()
            p.wait_for_timeout(500)
        shot(file[:-5])
    print("public pages OK",errors)
    assert not errors
    b.close()
