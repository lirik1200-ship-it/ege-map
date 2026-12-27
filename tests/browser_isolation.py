"""Два вымышленных учителя в одном профиле. Сеть и Supabase подменены."""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from harness import FAKE_SUPABASE

ROOT = Path(__file__).resolve().parents[1]
BASE = 'http://app.test/'
MOCK = FAKE_SUPABASE + """
const createMock=window.supabase.createClient;
window.supabase.createClient=()=>{
  const mock=createMock();
  const session=()=>{
    const id=localStorage.mockTeacher;
    return id?{user:{id,email:id+'@example.test'}}:null;
  };
  mock.auth.getSession=async()=>({data:{session:session()}});
  mock.auth.signInWithPassword=async({email})=>{
    localStorage.mockTeacher=email.split('@')[0];
    return mock.auth.getSession();
  };
  mock.auth.signOut=async()=>{
    if(window.offline) return {error:{message:'Offline'}};
    delete localStorage.mockTeacher;
    return {};
  };
  mock.auth.onAuthStateChange=cb=>{
    addEventListener('storage',e=>{
      if(e.key==='mockTeacher') cb(e.newValue?'SIGNED_IN':'SIGNED_OUT',session());
    });
  };
  return mock;
};
"""
errors=[]

def intercept(r):
    url=r.request.url.split('?')[0]
    if not url.startswith(BASE):
        errors.append('external request')
        return r.abort()
    name=url[len(BASE):]
    if name=='vendor/supabase.js':
        return r.fulfill(body=MOCK,content_type='application/javascript')
    path=(ROOT/name).resolve()
    if ROOT in path.parents and path.is_file():
        return r.fulfill(path=path)
    return r.abort()

def seed(tab):
    tab.wait_for_selector('#first-class')
    tab.evaluate("""async()=>{
      const owner=state.teacherId;
      for(const [suffix,code,exam] of [['1','11А-01','ege'],['2','11А-02','ege'],['3','11А-01','litoge']]){
        __db.students.push({id:owner+suffix,teacher_id:owner,name:code,exam_type:exam});
      }
      applyExam('ege'); await reloadData();route('screen-list');
    }""")

def login(tab,user):
    expect(tab.locator('#auth-email')).to_have_value('')
    for box in ['#consent-offer','#consent-privacy']:
        expect(tab.locator(box)).not_to_be_checked()
        tab.check(box)
    tab.fill('#auth-email',user+'@example.test')
    tab.fill('#auth-password','TestPass123')
    tab.click('#auth-submit')
    seed(tab)
    assert tab.evaluate('state.teacherId')==user
    assert tab.evaluate("!authEmail&&!authPass&&!document.querySelector('#auth-password')")
    assert '@example.test' not in tab.evaluate('JSON.stringify([localStorage,sessionStorage])')

def label(tab,text):
    tab.click('#screen-list details summary')
    tab.locator('.note-input').first.fill(text)
    tab.click('#save-notes')
    expect(tab.locator('#notes-msg')).to_have_text('Сохранено в этом браузере')

def upload(tab,notes,message):
    tab.set_input_files('#codebook-file',dict(name='test.json',mimeType='application/json',
                                               buffer=json.dumps(notes).encode()))
    expect(tab.locator('#codebook-msg')).to_contain_text(message)

with sync_playwright() as pw:
    b=pw.chromium.launch(channel=os.getenv('EGE_CHANNEL','chrome'))
    ctx=b.new_context()
    ctx.route('**/*',intercept)
    ctx.on('page',lambda tab:tab.on('pageerror',lambda e: errors.append(str(e))))
    p=ctx.new_page()
    ev=p.evaluate
    p.goto(BASE+'app.html')
    ev("""()=>{
        localStorage.setItem(CODEBOOK_KEY,JSON.stringify({'11А-01':'legacy-test'}));
        localStorage.setItem(ENTRY_DRAFT_KEY,JSON.stringify({exam:'ege',values:{t1:1}}));
        sessionStorage.setItem('ege-auth-email','legacy@test.invalid');
        localStorage.setItem(CONSENT_KEY,JSON.stringify({version:CONSENT_VERSION}));
    }""")
    p.reload()
    login(p,'alice')
    assert not p.locator('.note-input').first.input_value()
    label(p,'Тест А')
    assert 'Тест А' not in ev('JSON.stringify([__db,__calls])')
    ev("switchExam('litoge')")
    assert not p.locator('.note-input').first.input_value()
    label(p,'Тест ОГЭ')
    ev("switchExam('ege')")
    assert p.locator('.note-input').first.input_value()=='Тест А'
    ev("route('screen-account')")
    with p.expect_download() as dl:
        p.click('#codebook-export')
    backup=json.loads(dl.value.path().read_text())
    assert backup['notes']=={'alice1':'Тест А','alice3':'Тест ОГЭ'}
    ev("route('screen-entry')")
    score=p.locator('#screen-entry [data-task="1"]')
    expect(score).to_have_value('')
    score.fill('1')
    p.select_option('#entry-student','alice1')
    p.fill('#entry-date','2026-03-01')
    p.select_option('#entry-student','alice2')
    expect(p.locator('#entry-date')).to_have_value('2026-03-01')
    expect(score).to_have_value('')
    score.fill('0')
    ev("renderEntry('alice1')")
    expect(score).to_have_value('1')
    ev("renderEntry('alice2')")
    expect(score).to_have_value('0')
    p.click('#discard-draft')
    ev("renderEntry('alice1')")
    expect(score).to_have_value('1')
    print('PASS legacy isolation, per-student drafts')
    ev("window.onbeforeunload=null")
    p.reload()
    seed(p)
    ev("route('screen-entry')")
    expect(score).to_have_value('1')
    expect(p.locator('#entry-student')).to_have_value('alice1')
    other=ctx.new_page()
    other.goto(BASE+'app.html')
    seed(other)
    assert other.locator('.note-input').first.input_value()=='Тест А'
    p.once('dialog',lambda dialog:dialog.dismiss())
    p.click('#signout-btn')
    expect(score).to_have_value('1')
    p.once('dialog',lambda dialog:dialog.accept())
    p.click('#signout-btn')
    expect(other.locator('#auth-email')).to_be_visible(timeout=15000)
    assert 'Тест А' not in other.content()
    other.close()
    login(p,'bob')
    assert not ev("localStorage.getItem(draftKey('alice','ege'))")
    assert not p.locator('.note-input').first.input_value()
    assert not p.locator('#screen-list [data-local-code]').count()
    ev("route('screen-entry')")
    expect(score).to_have_value('')
    assert not p.locator('#discard-draft').count()
    ev("route('screen-account')")
    upload(p,backup,'другом аккаунте')
    assert not ev("Object.keys(codebook.read()).length")
    ev("route('screen-list')")
    label(p,'Тест Б')
    ev('window.offline=true')
    p.once('dialog',lambda d:d.accept())
    p.click('#signout-btn')
    assert ev('state.teacherId')=='bob'
    ev('window.offline=false')
    p.click('#signout-btn')
    login(p,'alice')
    assert p.locator('.note-input').first.input_value()=='Тест А'
    print('PASS two tabs, sign-out, offline retry, two accounts, same code')
    ev("route('screen-account')")
    upload(p,{'11А-01':'Неоднозначно','11А-02':'Вторая','999':'Нет'},'Пропущено: 2')
    assert ev('codebook.read()')=={'11А-01':'Тест А','11А-02':'Вторая'}
    ev("""async()=>{await api.renameStudent('alice1','11А-03');await reloadData();
                     codebook.update({alice1:null})}""")
    upload(p,backup,'Загружено подписей: 2.')
    assert ev("codebook.read()['11А-03']")=='Тест А'
    ev("""async()=>{await api.removeStudent('alice1');
        __db.students.push({id:'new',name:'11А-03',exam_type:'ege'}); await reloadData()}""")
    assert not ev("codebook.read()['11А-03']") and not ev("codebook.records().alice1")
    assert ev("localStorage.getItem(CODEBOOK_KEY)").find('legacy-test')>=0
    p.click('#acc-delete')
    p.fill('#acc-delete-word','УДАЛИТЬ')
    p.click('#acc-delete-go')
    expect(p.locator('#screen-account h1')).to_have_text('Аккаунт удалён')
    assert not ev("Object.keys(localStorage).some(k=>k.includes(':v2:alice'))")
    assert 'Тест Б' in ev('JSON.stringify(localStorage)')
    assert 'Тест А' not in p.content() and 'Тест ОГЭ' not in p.content()
    assert not errors,errors
    print('PASS file migration, renamed and reused codes, account deletion')
    b.close()
