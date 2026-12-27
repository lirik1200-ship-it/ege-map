// Локальная воронка первого сеанса. Никаких запросов, cookie и идентификаторов.
(() => {
  const params = new URLSearchParams(location.search);
  if (params.has("s") || params.has("legal") || window.top !== window) return;

  // При расширении кампании обновить вместе с таблицей ссылок.
  // Не принимаем произвольные UTM, поисковые фразы, рефереры или пути.
  const allowed = {
    utm_source: /^(vk|telegram|dzen|yandex|direct)$/,
    utm_medium: /^(social|paid_social|cpc|referral|organic)$/,
    utm_campaign: /^(launch_2027|pilot_2027)$/,
    utm_content: /^(v(0[1-9]|1\d|2[0-5])|c(0[1-9]|1\d|20)|search0[1-3]|profile)$/,
    utm_term: /^(teacher|tutor|excel)$/
  };
  function clean(values) {
    const result = {};
    for (const [key, valid] of Object.entries(allowed)) {
      if (typeof values?.[key] === "string" && valid.test(values[key])) result[key] = values[key];
    }
    return result;
  }

  const key = "ege.funnel.v1";
  let prior;
  try { prior = JSON.parse(sessionStorage.getItem(key)); } catch {}
  const incoming = clean(Object.fromEntries(params));
  const tags = incoming.utm_source ? incoming : clean(prior?.tags);
  const same = JSON.stringify(tags) === JSON.stringify(clean(prior?.tags));
  const events = new Set(["visit","demo_view","signup_start","signup_complete","class_created",
    "first_student","first_exam","analysis_view","report_view","pricing_interest","import_open"]);
  const seen = new Set(same && Array.isArray(prior?.seen) ? prior.seen.filter(n => events.has(n)) : []);
  function track(name) {
    if (!events.has(name) || seen.has(name)) return;
    seen.add(name);
    try { sessionStorage.setItem(key, JSON.stringify({tags, seen:[...seen]})); } catch {}
    try { window.egeTestAdapter?.({name, tags:{...tags}}); } catch {}
  }
  window.egeTrack = track;
  track("visit");
  if (location.hash === "#tarify" || params.has("buy")) track("pricing_interest");
  document.addEventListener("click", e => {
    const link = e.target.closest?.("a[href]");
    if (link?.origin === location.origin && (link.hash === "#tarify" || new URL(link.href).searchParams.has("buy")))
      track("pricing_interest");
  }, true);
})();
