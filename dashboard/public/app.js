'use strict';
const $ = s => document.querySelector(s);
const main = $('#main');
let info = null, rows = [], filter = '', words = '', view = 'day', ended = false;

/** Builds elements; text only ever goes in as text. */
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else if (k in n && k !== 'list') n[k] = v;
    else n.setAttribute(k, v);
  }
  n.append(...kids.filter(k => k !== null && k !== undefined));
  return n;
}
async function api(path, body) {
  const r = await fetch('/api/' + path, body === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-Panel': '1'}, body: JSON.stringify(body)});
  if (r.status === 401) { location.reload(); throw new Error('signed out'); }
  if (!r.ok) throw new Error(String(r.status));
  return r.json();
}
let toastTimer;
function toast(text) {
  $('#toast').textContent = text; $('#toast').className = 'show';
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { $('#toast').className = ''; }, 3500);
}
async function send(body, done) {
  try { await api('command', body); toast(alive() ? done : 'اتحفظ. هيتنفّذ أول ما الزنجباري يتصل.'); setTimeout(refresh, 5000); return true; }
  catch { toast('ما وصلتش. جرّب تاني.'); return false; }
}
const alive = () => info && info.seen && info.now - info.seen < 90;
const fmt = (ts, o) => new Intl.DateTimeFormat('ar-EG-u-nu-latn', o).format(new Date(ts));
const clock = ts => fmt(ts, {hour: 'numeric', minute: '2-digit'});
const dayName = ts => fmt(ts, {weekday: 'long', day: 'numeric', month: 'long'});

const STEPS = {Read: 'قرا ملف', Write: 'كتب ملف', Edit: 'عدّل ملف', Bash: 'شغّل أمر', WebSearch: 'بحث على النت', WebFetch: 'فتح صفحة',
  remember: 'حفظ معلومة', forget: 'مسح معلومة', search_log: 'رجع لليوميات', remind: 'حدد ميعاد', list_reminders: 'شاف المواعيد',
  cancel_reminder: 'لغى ميعاد', run_on_laptop: 'بعت شغل للاب توب', call_me: 'رن عليك', send_file: 'بعتلك ملف', Glob: 'دوّر على ملفات', Grep: 'دوّر جوه الملفات', ToolSearch: 'جهّز أداة'};
const RESULT = {ask: ' (سأل الأول)', deny: ' (ممنوع)'};
function title(r) {
  if (r.kind !== 'action') return r.title;
  const m = r.title.match(/^(اللاب توب: )?(\w+) \((\w+)\)$/);
  return m ? (m[1] || '') + (STEPS[m[2]] || m[2]) + (RESULT[m[3]] || '') : r.title;
}
function entry(r) {
  const chat = r.kind === 'you' || r.kind === 'answer', long = !chat && r.detail.length > 160;
  const body = chat ? el('div', {className: 'body', dir: 'auto'}, r.detail || r.title)
    : long ? el('details', {className: 'body', dir: 'auto'}, el('summary', {}, el('b', {}, title(r))), r.detail)
    : el('div', {className: 'body', dir: 'auto'}, el('b', {}, title(r)), r.detail ? '\n' + r.detail : '');
  return el('li', {className: (chat ? '' : r.kind === 'report' ? '' : 'step ') + r.kind}, el('time', {dateTime: new Date(r.ts).toISOString()}, clock(r.ts)), body);
}
function thread(list) {
  const out = []; let day = '', ol;
  for (const r of list) {
    const d = dayName(r.ts);
    if (d !== day) { day = d; ol = el('ol', {className: 'thread'}); out.push(el('h3', {className: 'day'}, d), ol); }
    ol.append(entry(r));
  }
  return out;
}
const FILTERS = [['', 'الكل'], ['you,answer', 'الكلام'], ['call', 'المكالمات'], ['file', 'الملفات'], ['action,laptop', 'الشغل'], ['approval', 'الموافقات'], ['error', 'المشاكل']];
async function load(more) {
  const p = new URLSearchParams({kinds: view === 'reports' ? 'report' : filter, q: view === 'reports' ? '' : words});
  if (more && rows.length) p.set('before', rows.at(-1).id);
  const got = await api('log?' + p);
  rows = more ? rows.concat(got) : got; ended = got.length < 100;
}
const older = () => ended ? null : el('p', {className: 'row'}, el('button', {onclick: async () => { await load(true); draw(); }}, 'هات الأقدم'));

const views = {
  day() {
    const box = el('input', {type: 'search', value: words, placeholder: 'دوّر في كل اللي حصل', className: 'grow', 'aria-label': 'بحث'});
    return [el('form', {className: 'row filters', onsubmit: async e => { e.preventDefault(); words = box.value; await load(); draw(); }}, box, el('button', {}, 'دوّر')),
      el('div', {className: 'row filters chips'}, ...FILTERS.map(([k, t]) => el('button', {'aria-pressed': String(k === filter), onclick: async () => { filter = k; await load(); draw(); }}, t))),
      ...(rows.length ? thread(rows) : [el('p', {className: 'empty'}, words || filter ? 'مفيش حاجة بالوصف ده.' : 'لسه مفيش حاجة مسجلة. ابعت أول طلب من تحت.')]), older()];
  },
  memory() {
    const t = el('input', {required: true, maxLength: 500, className: 'grow', placeholder: 'مثلًا: اجتماع الفريق كل حد الساعة 11', 'aria-label': 'معلومة جديدة'});
    return [el('h2', {}, 'اللي يعرفه عنك'), el('p', {className: 'lead'}, 'بيراجع المعلومات دي قبل كل رد وكل مكالمة. امسح أي حاجة غلط أو قديمة. ما تكتبش هنا باسوردات.'),
      el('form', {className: 'row filters', onsubmit: async e => { e.preventDefault(); if (await send({type: 'remember', text: t.value}, 'هيفتكرها')) t.value = ''; }}, t, el('button', {className: 'solid'}, 'احفظ')),
      info.facts.length ? el('ul', {className: 'list'}, ...info.facts.map(f => el('li', {}, el('div', {dir: 'auto'}, f.text),
        el('button', {className: 'text', onclick: e => { e.target.disabled = true; send({type: 'forget', target: f.id}, 'اتمسحت'); }}, 'امسح')))) : el('p', {className: 'empty'}, 'لسه ما يعرفش حاجة عنك. ضيف أول معلومة، أو قولها له في الشات.')];
  },
  dates() {
    const HOW = {message: 'رسالة', call: 'مكالمة', task: 'ينفّذ شغل'}, REP = {'': 'مرة واحدة', daily: 'كل يوم', weekly: 'كل أسبوع'};
    const at = el('input', {type: 'datetime-local', required: true, 'aria-label': 'الميعاد'}), t = el('input', {required: true, maxLength: 1000, className: 'grow', placeholder: 'يفكرك بإيه؟ أو يعمل إيه؟', 'aria-label': 'النص'});
    const how = el('select', {'aria-label': 'الطريقة'}, ...Object.entries(HOW).map(([v, x]) => el('option', {value: v}, x))), rep = el('select', {'aria-label': 'التكرار'}, ...Object.entries(REP).map(([v, x]) => el('option', {value: v}, x)));
    return [el('h2', {}, 'المواعيد الجاية'), el('p', {className: 'lead'}, 'في الميعاد هيبعتلك رسالة، أو يرن عليك، أو يعمل الشغل ويرد بالنتيجة.'),
      el('form', {className: 'row filters', onsubmit: async e => { e.preventDefault(); if (await send({type: 'remind', at: at.value, text: t.value, how: how.value, repeat: rep.value}, 'الميعاد اتحدد')) t.value = ''; }}, t, at, how, rep, el('button', {className: 'solid'}, 'حدد الميعاد')),
      info.reminders.length ? el('ul', {className: 'list'}, ...info.reminders.map(r => el('li', {}, el('div', {dir: 'auto'}, r.text, el('small', {}, `${dayName(r.due * 1000)}، ${clock(r.due * 1000)}، ${HOW[r.how]}، ${REP[r.repeat]}`)),
        el('button', {className: 'text', onclick: e => { e.target.disabled = true; send({type: 'cancel_reminder', target: r.id}, 'اتلغى'); }}, 'الغي')))) : el('p', {className: 'empty'}, 'مفيش مواعيد. حدد واحد من فوق، أو قوله: «فكرني بكرة الساعة 10».')];
  },
  reports: () => [el('h2', {}, 'التقارير اليومية'), el('p', {className: 'lead'}, 'كل يوم بيكتب ملخص للي اتعمل واللي ناقص.'), ...(rows.length ? thread(rows) : [el('p', {className: 'empty'}, 'أول تقرير هيظهر هنا بعد ميعاد التقرير اليومي.')]), older()],
  control() {
    const s = info.status || {}, row = (h, p, c) => el('div', {className: 'setting'}, el('div', {}, el('b', {}, h), el('p', {}, p)), c);
    const pick = (key, value, opts, label) => el('select', {'aria-label': label, onchange: e => send({type: 'setting', key, value: e.target.value}, 'اتغيّر')}, ...opts.map(([v, t]) => el('option', {value: v, selected: v === value}, t)));
    return [el('h2', {}, 'التحكم'),
      row('وقّف الشغل الحالي', 'بيوقف أي طلب شغال وأي شغل على اللاب توب. اللي خلص بيفضل زي ما هو.', el('button', {className: 'danger', onclick: () => send({type: 'stop'}, 'بيوقف')}, 'وقّف')),
      row('كلمني دلوقتي', s.calls ? 'هيرن على موبايلك.' : 'المكالمات مش متظبطة.', el('button', {disabled: !s.calls, onclick: () => send({type: 'call', text: 'طلبت مكالمة من الداش بورد'}, 'هيرن عليك')}, 'رن عليا')),
      row('إيقاف مؤقت', 'مش هينفّذ أي طلب جديد لحد ما تشغّله.', el('button', {'aria-pressed': String(!!s.paused), onclick: () => send({type: 'setting', key: 'paused', value: s.paused ? '' : '1'}, s.paused ? 'رجع يشتغل' : 'وقف مؤقتًا')}, s.paused ? 'شغّله تاني' : 'وقّفه مؤقتًا')),
      row('طريقة التفكير', 'السريع للأسئلة اليومية. العميق أبطأ وأحسن في الشغل الصعب.', pick('model', s.model || '', [['', 'العادي'], ['fast', 'سريع'], ['smart', 'عميق']], 'طريقة التفكير')),
      row('ميعاد التقرير اليومي', 'بيتبعت لك رسالة وبيتحفظ في التقارير.', pick('report_hour', s.report_hour || '22', [['off', 'من غير تقرير'], ...Array.from({length: 24}, (_, h) => [String(h), clock(new Date(2026, 0, 1, h).getTime())])], 'ميعاد التقرير')),
      el('h3', {}, 'اللاب توب'), el('p', {className: 'lead'}, s.role === 'pc' ? 'الزنجباري شغال من اللاب توب نفسه دلوقتي، فلو اتقفل مش هيرد.' : s.laptop ? 'متوصّل وجاهز للشغل على مشاريعك.' : 'مقفول. الشغل اللي محتاجه بيستناه.'),
      s.folders && s.folders.length ? el('ul', {className: 'list'}, ...s.folders.map(f => el('li', {}, el('div', {dir: 'ltr'}, f)))) : null,
      info.tasks.length ? el('ul', {className: 'list'}, ...info.tasks.map(t => el('li', {}, el('div', {dir: 'auto'}, t.text, el('small', {}, 'مستني اللاب توب')), el('button', {className: 'text', onclick: () => send({type: 'cancel_task', target: t.id}, 'اتلغى')}, 'الغي')))) : null,
      el('h3', {}, 'الدخول'), row('اخرج من هنا', 'لو الجهاز ده مش بتاعك.', el('button', {onclick: async () => { await api('logout', {}); location.reload(); }}, 'اخرج')),
      row('اخرج من كل الأجهزة', 'أي حد فاتح الداش بورد هيحتاج لينك جديد من موبايلك.', el('button', {className: 'danger', onclick: async () => { await api('logout', {all: true}); location.reload(); }}, 'اخرج من الكل'))];
  },
};
function draw() {
  main.replaceChildren(...views[view]().filter(Boolean));
  document.querySelectorAll('nav a').forEach(a => a.hash === '#' + view ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
}
function drawState() {
  const s = info.status, n = $('#state');
  n.className = alive() ? 'on' : 'off';
  n.textContent = !s ? 'لسه ما اتصلش بالداش بورد' : !alive() ? `مش متصل من ${clock(info.seen * 1000)}`
    : s.paused ? 'متوقف مؤقتًا' : s.in_call ? 'بيكلمك دلوقتي' : s.busy || s.laptop_busy ? 'شغال على طلبك'
    : s.role === 'pc' ? 'صاحي على اللاب توب' : s.laptop ? 'صاحي، واللاب توب متوصّل' : 'صاحي، واللاب توب مقفول';
}
const typing = () => main.contains(document.activeElement) && /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName);
async function refresh() {
  try {
    const old = JSON.stringify([info && info.facts, info && info.reminders, info && info.tasks, info && info.status]);
    info = await api('overview'); drawState();
    let changed = old !== JSON.stringify([info.facts, info.reminders, info.tasks, info.status]);
    if (view === 'day' && !words && !filter) {
      const fresh = await api('log?' + new URLSearchParams(rows.length ? {after: rows[0].id} : {}));
      if (fresh.length) { rows = fresh.concat(rows); changed = true; }
      else if (view === 'day') changed = false;
    }
    if (changed && !typing()) draw();
  } catch (e) { if (e.message !== 'signed out') { $('#state').className = 'off'; $('#state').textContent = 'مفيش اتصال بالداش بورد'; } }
}
async function go() {
  view = views[location.hash.slice(1)] ? location.hash.slice(1) : 'day';
  if (view === 'day' || view === 'reports') await load();
  draw(); scrollTo(0, 0);
}
addEventListener('hashchange', go);
$('#say').addEventListener('submit', async e => {
  e.preventDefault(); const t = $('#words');
  if (t.value.trim() && await send({type: 'ask', text: t.value}, 'وصلته، والرد هيظهر هنا وعلى موبايلك')) { t.value = ''; }
});
$('#words').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && matchMedia('(pointer:fine)').matches) { e.preventDefault(); $('#say').requestSubmit(); } });
(async () => { info = await api('overview'); drawState(); await go(); setInterval(() => { if (!document.hidden) refresh(); }, 4000); })().catch(() => { $('#state').textContent = 'الداش بورد مش بيرد. حدّث الصفحة.'; });
