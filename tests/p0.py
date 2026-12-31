"""Offline regression checks. Run python3 tests/p0.py with Chrome and Playwright."""
import os
import json
import re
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


def coverage(page):
    page.evaluate("""() => {
      applyExam('ege');
      const max = obj => Object.fromEntries(Object.entries(obj).filter(([,v])=>!v.derived).map(([k,v])=>[k,v.max]));
      const full = buildExam({date:'2026-12-01',results:max(EXAMS.ege.tasks),essay:max(ESSAY_CRITERIA)});
      const one = buildExam({date:'2026-12-02',results:{_set:true},essay:{К1:1}});
      const st = {code:'А-1',id:'a',exams:[full,one]}, er=essayReport(st);
      const check=(v,msg)=>{if(!v) throw Error(msg)};
      check(er.count===1 && er.avg===22 && er.last===22 && er.delta===null,'totals');
      check(er.rows[0].attempts===2 && er.rows[1].attempts===1,'attempts');
      check(er.blocks.find(b=>b.block==='Грамотность').last===12,'grammar');
      const s=summarize(st), fc=forecast(st,weaknessReport(st,KNOWN_TASKS));
      const partial=essayReport({...st,exams:[one]});
      check(partial.last===null && partial.avg===null && !partial.count,'partial');
      for(const report of [er,partial]){
        const text=reportText(st,s,fc,[],report), doc=reportDocument(st,s,fc,[],report,{}), screen=essayMarkup(report);
        for(const str of [text,doc])check(str.includes('Последняя полная проверка — 22 из 22')===!!report.count,'summary');
        check(screen.includes('Все критерии')===!!report.count,'screen');
        for(const str of [text,doc,screen])check(str.includes('К1')&&!/NaN|>null<|>undefined</.test(str),'cells');
      }
      const zero=buildExam({date:'2026-12-03',results:{_set:true},essay:Object.fromEntries(CRITERIA_KEYS.map(k=>[k,0]))});
      const z=essayReport({exams:[full,one,zero]});
      check(z.last===0 && z.count===2 && z.avg===11 && z.delta===-22,'zero');
      const g=groupReport([{...st,exams:[one]}],KNOWN_TASKS,one.key);
      check(g.essayRows.length===1 && g.essayParts[0].rate===null,'group');
      applyExam('oge');
      const grammar=essay=>buildExam({date:'2026-12-01',results:{_set:true},essay});
      check(essayReport({exams:[grammar({ГК1:0})]}).grammar===null,'missing grammar');
      check(essayReport({exams:[grammar({ГК1:3,ГК2:3,ГК3:3,ГК4:3}),grammar({ГК1:0})]}).grammar===12,'full grammar');
    }""")


def imports(page):
    page.evaluate(r"""() => {
      switchExam('ege'); route('screen-import');
      const check=(v,msg)=>{if(!v)throw Error(msg)};
      const read=(h,v)=>parseImportText('код;дата;'+h+'\nА-1;01.12.2026;'+v);
      for(const v of ['0,5','1/2','1?','-1','1.0','+1','1e0','2','нет']){
        const row=read('1;К1;2',v+';'+v+';1').rows[0];
        check(row.issues.length===2 && row.results[1]===undefined && row.essay.К1===undefined,v);
      }
      const row=read('1;К1;2','0;0;').rows[0];
      check(!row.issues.length && row.results[1]===0 && row.essay.К1===0 && row.results[2]===undefined,'zero');
      for(const h of ['1;1','1;№ 1','1;задание 1','К1;K1','код;1','дата;1','класс;группа;1'])
        check(read(h,'1;0').error.includes('повторяется'),h);
      for(const id of Object.keys(EXAMS)){
        const {tasks,crit}=examImportSpec(id);
        const cols=importColumns(['код','класс','дата',...tasks.map(String),...crit],EXAMS[id]);
        check(!cols.error && Object.keys(cols.map.criteria).length===crit.length && Object.keys(cols.map.tasks).length===tasks.length,id);
      }
    }""")
    upload = lambda text: page.locator('#file-input').set_input_files({
        "name":"test.csv", "mimeType":"text/csv", "buffer":text.encode()})
    upload("код;дата;1\nА-1;01.12.2026;1?\nА-2;01.12.2026;0")
    page.wait_for_selector('#do-import:enabled')
    assert "Целое от" in page.locator('#import-result').inner_text()
    upload("код;дата;1;1\nА-1;01.12.2026;0;1")
    page.wait_for_selector('#import-result:has-text("повторяется")')
    assert not page.locator('#do-import').count()
    page.evaluate("""() => {
      const sheet=(name,head)=>({name,data:'<worksheet><sheetData>'+[head,['А-1','01.12.2026','1','0']].map((row,i)=>
        '<row r="'+(i+1)+'">'+row.map((v,j)=>'<c r="'+xlsxCol(j)+(i+1)+'" t="inlineStr"><is><t>'+v+'</t></is></c>').join('')+'</row>').join('')+'</sheetData></worksheet>'});
      const blob=xlsxPackSheets([sheet('Баллы',['код','дата','1','2']),sheet('Биология',['код','дата','1','№1'])],XLSX_STYLES);
      readImportFile(new File([blob],'test.xlsx'));
    }""")
    page.wait_for_selector('#import-result:has-text("Биология"):has-text("повторяется")')
    assert not page.locator('#do-import,[data-book-item]').count()


def entry(page):
    page.evaluate("""async() => {
      switchExam('ege');
      await api.addStudents([{code:'11А-01',classId:null}]);
      await reloadData();
      route('screen-entry');
      renderEntry(state.students[0].id);
    }""")
    first = page.locator('input[data-task="1"]')
    second = page.locator('input[data-task="2"]')
    criterion = page.locator('input[data-criterion="К1"]')
    save = page.locator('#entry-save')
    for width in (320,390,768,1440):
        page.set_viewport_size({"width":width,"height":800})
        first.fill("9")
        assert first.input_value()=="9" and first.get_attribute('aria-invalid')=='true'
        hint = page.locator('#'+first.get_attribute('aria-describedby'))
        assert hint.is_visible() and "1" in hint.inner_text() and save.is_disabled()
        assert hint.evaluate("el=>el.scrollWidth<=el.clientWidth && el.getBoundingClientRect().right<=innerWidth")
        assert page.locator('#entry-primary').inner_text()=="0"
        first.press("Enter")
        assert first.evaluate("el=>document.activeElement===el") and second.input_value()==""
        page.keyboard.press("1")
        assert first.input_value()=="1" and second.evaluate("el=>document.activeElement===el")
        assert save.is_enabled() and not hint.count()
    for value in ["1/2","0,5","1?","-1","1.5","9"]:
        criterion.fill(value)
        assert criterion.input_value()==value and save.is_disabled()
        second.fill("1")
        assert criterion.get_attribute("aria-invalid")=="true" and save.is_disabled()
    page.locator('[data-entry-mode="set"]').click()
    page.evaluate("renderEntry(state.students[0].id)")
    assert criterion.input_value()=="9" and save.is_disabled()
    page.evaluate("document.querySelector('#entry-save').onclick({currentTarget:document.querySelector('#entry-save')})")
    assert criterion.evaluate("el=>document.activeElement===el")
    criterion.fill("1")
    assert save.is_enabled()
    first.fill("9")
    page.locator('#entry-clear').click()
    assert save.is_enabled() and not page.locator('.entry-error').count()
    first.fill("0")
    second.fill("1")
    save.click()
    page.wait_for_function("state.students[0].exams.length===1")
    assert page.evaluate("state.students[0].exams[0].scores")=={"1":0,"2":1}


def kim(page):
    widget = (ROOT / 'widget.html').read_text()
    profiles = json.loads(re.search(r'var P=(\{.*?\}), C=window',widget)[1])
    page.evaluate(r"""async profiles=>{
      const check=(v,msg)=>{if(!v)throw Error(msg)};
      const max = obj => Object.fromEntries(Object.entries(obj).filter(([,v])=>!v.derived).map(([k,v])=>[k,v.max]));
      const full = () => ({date:'2026-12-01',results:max(EGE_TOPICS),essay:max(ESSAY_CRITERIA)});
      for(const [id,p] of Object.entries(EXAMS)){
        applyExam(id);
        const cal=profiles[EXAM_FAMILY[id]][p.subjectId], raw=full();
        check(cal.max===p.maxPrimary && buildExam(raw).primary===p.maxPrimary,id+' max');
        for(let i=0;i<=p.maxPrimary;i++){
          const expected=cal.s?.[i]??cal.m.find(([m,a,b])=>i>=a&&i<=b)[0];
          check(p.score(i,raw.essay,raw.results).value===expected,id+' '+i);
        }
      }
      applyExam('oge');
      const exam=buildExam(full());
      check(exam.primary===38 && exam.scores[13]===8 && exam.secondary===5 && exam.percent===100,'Russian');
      check([37,38].every(n=>ogeMark(n,exam.essay).mark===5),'top');
      check(ogeMark(33,{ГК1:3,ГК2:3,ГК3:2}).mark===4 && ogeMark(33,{ГК1:3,ГК2:3,ГК3:3}).mark===5,'grammar');
      const read=(h,v)=>parseImportText('код;дата;'+h+'\nА-1;01.12.2026;'+v).rows[0];
      check(!read('СК2','4').issues.length && read('СК2','5').issues.length,'import');
      const sheets=await xlsxReadBook(await xlsxTemplateBlob('oge').arrayBuffer());
      const [head,limits]=sheets.find(s=>s.examId==='oge').text.split('\n').map(l=>l.split(';'));
      check(limits[head.indexOf('СК2')]==='4','Excel');
      route('screen-entry');renderEntry('');
      const field=document.querySelector('[data-criterion="СК2"]');
      check(field.max==='4','form');
      applyExam('bioege');
      const raw=full(), current=buildExam(raw);
      check(current.scores[21]===1 && current.scores[26]===4 && current.primary===57,'bio');
      check(read('21;26','2;3').issues.length && !read('21;26','1;4').issues.length,'bio import');
      raw.results[21]=2;raw.results[26]=3;
      const old=buildExam({...raw,id:'old'}), st={code:'А-1',id:'s',exams:[old]};
      check(old.primary===57 && old.scores[21]===2 && old.scores[26]===3,'history');
      check(weaknessReport(st,[21,26]).every(r=>r.rate===1),'analysis');
      check(essayReport(st).blocks.every(b=>b.last===b.max && b.rate===1),'parts');
      const both=[st,{id:'t',code:'А-2',exams:[current]}];
      const g=groupReport(both,KNOWN_TASKS,'last');
      check(g.rows.every(r=>r.rate===1) && g.essayParts.every(b=>b.rate===1),'class');
      const file=resultsBook(both,[old],false,null);
      const xml=await zipText(unzipEntries(await file.arrayBuffer())['xl/worksheets/sheet1.xml']);
      check(xml.includes('1–2') && xml.includes('3–4') && xml.includes('SUM(X4:X5)/3'),'mixed Excel');
      const set=buildExam({results:{21:2,26:3,_set:true}});
      check(set.setMax===5 && set.primary===5,'set');
      __db.students.push({id:'s',name:'А-1',exam_type:'bioege'});
      __db.exams.push({id:'old',student_id:'s',exam_date:raw.date,results:raw.results,essay:{}});
      await reloadData();
      renderEntry('s',state.students[0].exams[0]);
    }""", profiles)
    assert page.locator('input[data-task="21"]').input_value()=="2"
    assert page.locator('input[data-task="26"]').input_value()=="3"
    assert page.locator("#entry-save").is_enabled()
    page.locator('input[data-task="1"]').fill("0")
    page.locator("#entry-save").click()
    page.wait_for_function("__db.exams[0].results[1]===0 && state.screen!=='screen-entry'")
    assert page.evaluate("__db.exams[0].results[21]===2 && __db.exams[0].results[26]===3")
    page.evaluate("route('screen-entry')")
    page.evaluate("renderEntry('s')")
    page.locator('input[data-task="21"]').fill("2")
    assert page.locator("#entry-save").is_disabled()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("EGE_CHANNEL", "chrome"))
        for test in (literature,coverage,imports,entry,kim,):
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
