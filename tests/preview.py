"""Loopback-only preview. Never serve a real Supabase client, even on refresh."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from harness import FAKE_SUPABASE

ROOT = Path(__file__).resolve().parents[1]
MOCK = (FAKE_SUPABASE
        .replace("window.__calls = [];", """
window.__calls = [];
window.__noSession = !sessionStorage.previewLogin;
""")
        .replace("plan:'free'", "plan:sessionStorage.previewPlan||'free'")
        .replace("window.__calls.push({signUp:a}); return Promise.resolve({data:{session:null}, error:null});", """
          if(sessionStorage.previewMail) return Promise.resolve({data:{session:null},error:null});
          window.__noSession=false; sessionStorage.previewLogin='1';
          return Promise.resolve({data:{session:{user}},error:null});""")
        .replace("window.__calls.push({signIn:a});", "window.__noSession=false; sessionStorage.previewLogin='1';")
        .replace("signOut: ()=>Promise.resolve({error:null})", "signOut: ()=>{delete sessionStorage.previewLogin; return Promise.resolve({error:null})}")
        .replace("let rows = db[table]", """if (window.__fail === table+':'+st.op) {
          window.__fail=null; return res({data:null,error:{message:'Тестовый сбой сети'}});
        }
        let rows = db[table]""")
        .replace("return Promise.resolve({data:{action:'https://yoomoney.ru/quickpay/confirm', fields:{sum:'1'}}, error:null})",
                 "return Promise.resolve({data:null,error:{message:'Только предпросмотр'}})"))
assert 'yoomoney' not in MOCK and 'signUp:a' not in MOCK

PREVIEW = """
<script>
const previewParams=new URLSearchParams(location.search);
if(previewParams.has('reset')) {
  for(const key of ['previewLogin','previewPlan','previewMail','previewEvents','ege.funnel.v1','ege.skipHints','ege-buy']) sessionStorage.removeItem(key);
  if(previewParams.get('plan')==='standard') sessionStorage.previewPlan='standard';
}
window.egeTestAdapter=event=>{
  const events=JSON.parse(sessionStorage.previewEvents||'[]');
  events.push(event);
  sessionStorage.previewEvents=JSON.stringify(events);
};
document.addEventListener('click', e=>{
  const a=e.target.closest('a');
  if(a && a.href && !a.href.startsWith('blob:') && new URL(a.href).origin!==location.origin) e.preventDefault();
},true);
document.addEventListener('DOMContentLoaded',()=>{
  const bar=document.createElement('div');
  bar.style.cssText='background:#0c0c0a;color:white;text-align:center;padding:6px;font:13px/1.5 system-ui';
  bar.innerHTML='Тест без отправки · '+(sessionStorage.previewPlan?'30 мест':'3 места')+
    ' · До обновления страницы <button hidden style="color:inherit;background:transparent;border:0;text-decoration:underline">Заполнить тестовый вход</button>';
  bar.querySelector('button').onclick=()=>{
    for(const [id,value] of [['auth-email','teacher@example.test'],['auth-password','Preview123!']]){
      const input=document.getElementById(id);
      if(input){ input.value=value; input.dispatchEvent(new Event('input',{bubbles:true})); }
    }
    document.getElementById('auth-email')?.focus();
  };
  const sync=()=>{bar.querySelector('button').hidden=!document.body.classList.contains('on-auth')};
  document.body.prepend(bar);
  new MutationObserver(sync).observe(document.body,{attributes:true,attributeFilter:['class']});
  sync();
});
</script>"""

class Preview(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.send_error(405)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/':
            path = '/index.html'
        file = (ROOT / path[1:]).resolve()
        if ROOT not in file.parents or not file.is_file() or file.suffix not in {
            '.js','.html','.css','.woff2','.woff','.svg','.ico','.jpg','.png','.mp4'
        }:
            return self.send_error(404)
        if file == ROOT / 'vendor/supabase.js':
            data = MOCK.encode()
        elif file.suffix == '.html':
            html = file.read_text().replace('https://ege-map.ru', 'http://'+self.server.server_address[0]+':'+str(self.server.server_port))
            if file.name in ('app.html','index.html'):
                html = html.replace('<head>','<head>'+PREVIEW,1)
            data = html.encode()
        else:
            data = file.read_bytes()
        self.send_response(200)
        self.send_header('Content-type',self.guess_type(str(file)))
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"connect-src 'self' blob: data:; form-action 'none'; script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; frame-src 'self' blob:; img-src 'self' blob: data:; media-src 'self' blob:")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

def server(port=0):
    return ThreadingHTTPServer(('127.0.0.1',port), Preview)

if __name__ == '__main__':
    server(8765).serve_forever()
