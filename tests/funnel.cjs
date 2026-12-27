// node tests/funnel.cjs [links.json] — автономная проверка адаптера, без сети.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const code = new vm.Script(fs.readFileSync(path.join(__dirname, "../funnel.js"), "utf8"));
const events = [], storage = new Map();
const sessionStorage = {getItem: k=>storage.get(k),setItem: (k,v)=>storage.set(k,v)};
function page(url, options={}) {
  const window = {egeTestAdapter:event=>events.push(JSON.parse(JSON.stringify(event)))};
  window.top = window;
  code.runInNewContext({window,location:new URL(url,"http://127.0.0.1/"),URL,URLSearchParams,
    sessionStorage,crypto:require("node:crypto"),setTimeout:()=>0,clearTimeout(){}, document:{cookie:"ege_choice=v1_yes",addEventListener(){}},...options});
  return window;
}
const publicPage=page("https://ege-map.ru/app.html?demo=1&utm_source=vk");
assert.equal(publicPage.egeTrack,undefined);
assert.equal(storage.size,0);
const no=page("/?utm_source=vk",{document:{cookie:"",addEventListener(){}}});
no.egeTrack("first_exam");
assert.equal(events.length,0);
assert.equal(storage.size,0);
const a = page("/?utm_source=vk&utm_content=c01&name=Private&utm_term=12345");
a.egeTrack("visit");
a.egeTrack("not_an_event");
a.egeTrack("demo_view", {name:"Private",score:95});
page("/app.html?demo=1").egeTrack("demo_view");
assert.deepEqual(events, ["visit","demo_view"].map(name=>({name,tags:{utm_source:"vk",utm_content:"c01"}})));
assert.equal(page("/app.html?s=private").egeTrack,undefined);
assert.equal(page("/app.html?legal=privacy").egeTrack,undefined);
const b = page("/?utm_source=yandex&utm_medium=cpc");
assert.deepEqual(events.at(-1),{name:"visit",tags:{utm_source:"yandex",utm_medium:"cpc"}});
b.egeTestAdapter=()=>{throw Error("offline")};
b.egeTrack("pricing_interest");
assert.doesNotThrow(()=>page("/", {sessionStorage:null}).egeTrack("first_exam"));
if (process.argv[2]) {
  const urls=JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
  assert.equal(new Set(urls).size,urls.length);
  for (const raw of urls) {
    const url=new URL(raw);
    assert.equal(url.origin,"https://ege-map.ru");
    assert.ok(url.pathname==="/" || (url.pathname==="/app.html" && url.searchParams.get("demo")==="1"));
    const tags=Object.fromEntries([...url.searchParams].filter(([k])=>k.startsWith("utm_")));
    assert.equal(Object.keys(tags).length,5);
    storage.clear();
    events.length=0;
    page(url.pathname+url.search);
    page("/app.html?signup=1").egeTrack("signup_start");
    assert.deepEqual(events,[{name:"visit",tags},{name:"signup_start",tags}]);
  }
  console.log("Validated URLs:",urls.length);
}
console.log("Funnel OK");
