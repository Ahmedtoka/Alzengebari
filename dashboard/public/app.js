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
  try { await api('command', body); toast(alive() ? done : 'Saved. It will run as soon as Alzengebari connects.'); setTimeout(refresh, 5000); return true; }
  catch { toast('Not sent. Try again.'); return false; }
}
const alive = () => info && info.seen && info.now - info.seen < 90;
const fmt = (ts, o) => new Intl.DateTimeFormat('en-GB', o).format(new Date(ts));
const clock = ts => fmt(ts, {hour: 'numeric', minute: '2-digit', hour12: true});
const dayName = ts => fmt(ts, {weekday: 'long', day: 'numeric', month: 'long'});

const STEPS = {Read: 'Read a file', Write: 'Wrote a file', Edit: 'Edited a file', Bash: 'Ran a command', WebSearch: 'Searched the web', WebFetch: 'Opened a page',
  remember: 'Saved a fact', forget: 'Forgot a fact', search_log: 'Looked in the log', remind: 'Set a reminder', list_reminders: 'Checked the reminders',
  cancel_reminder: 'Cancelled a reminder', watch_mail: 'Changed whose mail rings', research_brand: 'Started a brand study', shop_prices: 'Read a shop\u2019s prices', ad_library: 'Looked at running ads', brand_report: 'Wrote the brand report', run_on_laptop: 'Sent work to the laptop', call_me: 'Called you', send_file: 'Sent you a file', Glob: 'Looked for files', Grep: 'Searched in files', ToolSearch: 'Got a tool ready', last_chat: 'Read the last chat', live_report: 'Read a live report', query_system: 'Asked a live system', find_mail: 'Looked in your mail', read_mail: 'Read a message', mail_attachment: 'Saved an attachment', find_sheets: 'Looked for spreadsheets', read_sheet: 'Read a spreadsheet', make_sheet: 'Made a spreadsheet', open_chat: 'Opened a chat in Claude', write_chat: 'Wrote in a Claude chat', work_in_copy: 'Worked on a copy of a project', find_chats: 'Looked in your chats', read_chat: 'Read a chat', recent_projects: 'Checked recent projects'};
const RESULT = {ask: ' (asked first)', deny: ' (not allowed)'};
// The assistant writes its log in Arabic, the language of the conversation; its titles are shown in English.
const TITLES = [[/^مكالمة (\d+) ثانية$/, 'Call, $1 seconds'], [/^مكالمة ما اتردش عليها$/, 'Missed call'], [/^وافقت: /, 'Approved: '], [/^وقته خلص: /, 'Timed out: '], [/^اترفض: /, 'Declined: '], [/^اترفض أو وقته خلص: /, 'Refused or expired: '],
  [/^وافقت بصوتك: /, 'Approved aloud: '], [/^نتيجة: /, 'Result: '], [/^تقرير /, 'Report '], [/^من الداش بورد: /, 'From the dashboard: '], [/^ملف منك: /, 'File from you: '], [/^ملف اتبعتلك: /, 'File sent to you: '],
  [/^شغل مستني اللاب توب$/, 'Work waiting for the laptop'], [/^اللاب توب اتوصّل$/, 'Laptop connected'], [/^اللاب توب فصل$/, 'Laptop disconnected'], [/^حفظ معلومة$/, 'Saved a fact'], [/^مسح معلومة$/, 'Forgot a fact'],
  [/^جه ميعاد مكالمة$/, 'Time for a call'], [/^جه ميعاد شغل$/, 'Time for some work'], [/^جه ميعاد$/, 'Reminder'],
  [/يبدأ شغل على اللاب توب$/, 'start work on the laptop'], [/يشغّل أمر على جهازك \(الأمر يقدر يوصل لأي حاجة عليه\)$/, 'run a command on your computer (it can reach anything there)'],
  [/يفتح صفحة على الإنترنت$/, 'open a web page'], [/يحدد شغل يتعمل لوحده في ميعاد$/, 'schedule work to run by itself'], [/يحفظ معلومة في الذاكرة$/, 'save a fact in memory'], [/يعدّل ملف إعدادات$/, 'edit a settings file'], [/يستبدل ملف موجود بالكامل$/, 'replace a whole file']];
function title(r) {
  if (r.kind !== 'action') return TITLES.reduce((t, [a, b]) => t.replace(a, b), r.title);
  const m = r.title.match(/^(اللاب توب: )?(\w+) \((\w+)\)$/);
  return m ? (m[1] ? 'Laptop: ' : '') + (STEPS[m[2]] || m[2]) + (RESULT[m[3]] || '') : r.title;
}
function entry(r) {
  const chat = r.kind === 'you' || r.kind === 'answer', long = !chat && r.detail.length > 160;
  const body = chat ? el('div', {className: 'body', dir: 'auto'}, r.detail || r.title)
    : long ? el('details', {className: 'body'}, el('summary', {}, el('b', {}, title(r))), el('div', {dir: 'auto'}, r.detail))
    : el('div', {className: 'body'}, el('b', {}, title(r)), r.detail ? el('div', {dir: 'auto'}, r.detail) : null);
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
/** A table from a live system. One with a day in its first column is drawn as bars too. */
const num = s => s !== '' && s !== null && !isNaN(s) ? Number(s) : null;
const show = s => num(s) === null || /^\d{4}-/.test(s) ? s : num(s).toLocaleString('en-US', {maximumFractionDigits: 2});
function figure(f) {
  const [head, ...body] = f.rows, days = body.length > 4 && body.every(r => /^\d{4}-\d\d-\d\d/.test(r[0]) && num(r[1]) !== null);
  const top = days ? Math.max(1, ...body.map(r => num(r[1]))) : 0;
  const bars = days ? el('div', {className: 'bars', role: 'img', 'aria-label': `${head[1]} by day, highest ${show(String(top))}`}, ...body.map(r => {
    const b = el('i', {title: `${r[0]}: ${show(r[1])}`}); b.style.height = Math.max(1, num(r[1]) / top * 100) + '%';
    return el('span', {}, b, el('small', {}, r[0].slice(8, 10)));
  })) : null;
  const table = el('div', {className: 'wide'}, el('table', {}, el('thead', {}, el('tr', {}, ...head.map(h => el('th', {}, h.replaceAll('_', ' ').trim())))),
    el('tbody', {}, ...body.map(r => el('tr', {}, ...r.map(c => el('td', {dir: 'auto', className: num(c) === null ? '' : 'n'}, show(c))))))));
  return el('section', {className: 'figure'}, el('h3', {}, f.name.charAt(0).toUpperCase() + f.name.slice(1).replaceAll('-', ' ')), el('small', {}, `Read ${f.at}`), el('p', {className: 'lead', dir: 'auto'}, f.about), bars, days ? el('details', {}, el('summary', {}, 'Show the numbers'), table) : table);
}
const FILTERS = [['', 'All'], ['you,answer', 'Chat'], ['call', 'Calls'], ['file', 'Files'], ['action,laptop', 'Work'], ['approval', 'Approvals'], ['error,watch', 'Problems']];
const KIND = {reports: 'report', meetings: 'meeting'};
async function load(more) {
  const p = new URLSearchParams({kinds: KIND[view] || filter, q: KIND[view] ? '' : words});
  if (more && rows.length) p.set('before', rows.at(-1).id);
  const got = await api('log?' + p);
  rows = more ? rows.concat(got) : got; ended = got.length < 100;
}
const older = () => ended ? null : el('p', {className: 'row'}, el('button', {onclick: async () => { await load(true); draw(); }}, 'Show older'));

const views = {
  day() {
    const box = el('input', {dir: 'auto', type: 'search', value: words, placeholder: 'Search everything that happened', className: 'grow', 'aria-label': 'Search'});
    return [el('form', {className: 'row filters', onsubmit: async e => { e.preventDefault(); words = box.value; await load(); draw(); }}, box, el('button', {}, 'Search')),
      el('div', {className: 'row filters chips'}, ...FILTERS.map(([k, t]) => el('button', {'aria-pressed': String(k === filter), onclick: async () => { filter = k; await load(); draw(); }}, t))),
      ...(rows.length ? thread(rows) : [el('p', {className: 'empty'}, words || filter ? 'Nothing matches.' : 'Nothing here yet. Send your first request below.')]), older()];
  },
  memory() {
    const t = el('input', {dir: 'auto', required: true, maxLength: 500, className: 'grow', placeholder: 'For example: team meeting every Sunday at 11', 'aria-label': 'New fact'});
    return [el('h2', {}, 'What it knows about you'), el('p', {className: 'lead'}, 'It reads these before every reply and call. Remove anything wrong or out of date. Never write passwords here.'),
      el('form', {className: 'row filters', onsubmit: async e => { e.preventDefault(); if (await send({type: 'remember', text: t.value}, 'It will remember')) t.value = ''; }}, t, el('button', {className: 'solid'}, 'Save')),
      info.facts.length ? el('ul', {className: 'list'}, ...info.facts.map(f => el('li', {}, el('div', {dir: 'auto'}, f.text),
        el('button', {className: 'text', onclick: e => { e.target.disabled = true; send({type: 'forget', target: f.id}, 'Removed'); }}, 'Remove')))) : el('p', {className: 'empty'}, 'It knows nothing about you yet. Add the first fact, or tell it in the chat.')];
  },
  dates() {
    const HOW = {message: 'Message', call: 'Call', news: 'Call me with the latest', task: 'Do some work'}, REP = {'': 'Once', 'every:1h': 'Every hour', 'every:3h': 'Every 3 hours', 'every:6h': 'Every 6 hours', 'every:12h': 'Every 12 hours', daily: 'Every day', weekly: 'Every week'};
    const often = r => REP[r.repeat] || r.repeat.replace(/^every:(\d+)([hm])$/, (_, n, u) => `Every ${n} ${u === 'h' ? 'hours' : 'minutes'}`), hours = r => { const m = /^(\d+)-(\d+)$/.exec(r.hours || ''); return m && r.hours !== '0-24' ? `, between ${m[1]}:00 and ${m[2]}:00` : ''; };
    const at = el('input', {type: 'datetime-local', required: true, 'aria-label': 'When'}), t = el('input', {dir: 'auto', required: true, maxLength: 1000, className: 'grow', placeholder: 'Remind you of what, or do what?', 'aria-label': 'Text'});
    const how = el('select', {'aria-label': 'How'}, ...Object.entries(HOW).map(([v, x]) => el('option', {value: v}, x))), rep = el('select', {'aria-label': 'Repeat'}, ...Object.entries(REP).map(([v, x]) => el('option', {value: v}, x)));
    return [el('h2', {}, 'Coming up'), el('p', {className: 'lead'}, 'When the time comes it messages you, calls you, finds out the latest and calls to tell you, or does the work and sends the result. What repeats within the day stays quiet from midnight to 9.'),
      el('form', {className: 'row filters', onsubmit: async e => { e.preventDefault(); if (await send({type: 'remind', at: at.value, text: t.value, how: how.value, repeat: rep.value}, 'Reminder set')) t.value = ''; }}, t, at, how, rep, el('button', {className: 'solid'}, 'Set reminder')),
      info.reminders.length ? el('ul', {className: 'list'}, ...info.reminders.map(r => el('li', {}, el('div', {dir: 'auto'}, r.text, el('small', {}, `${dayName(r.due * 1000)}, ${clock(r.due * 1000)}, ${HOW[r.how]}, ${often(r)}${hours(r)}`)),
        el('button', {className: 'text', onclick: e => { e.target.disabled = true; send({type: 'cancel_reminder', target: r.id}, 'Cancelled'); }}, 'Cancel')))) : el('p', {className: 'empty'}, 'No reminders. Set one above, or ask in the chat: “Remind me tomorrow at 10”.')];
  },
  figures() {
    const f = info.figures || [];
    return [el('h2', {}, 'Figures'), el('p', {className: 'lead'}, 'Read from your live systems every hour from 8 to midnight while the laptop is on. Each shows when it was read.'),
      ...(f.length ? [...f].sort((a, b) => /-by-day$/.test(b.name) - /-by-day$/.test(a.name)).map(figure) : [el('p', {className: 'empty'}, 'No figures yet. They show here after the laptop reads them.')]),
      el('p', {className: 'row more'}, el('a', {href: '#reports'}, 'Daily reports'))];
  },
  meetings: () => [el('h2', {}, 'Meetings'), el('p', {className: 'lead'}, 'Tap Meeting in the app, or say “ابدأ الميتينج” in a call. Say “خلصنا الميتينج” to end it. The summary comes here and as a message.'),
    ...(rows.length ? rows.map(r => el('details', {className: 'meeting', open: r === rows[0]}, el('summary', {dir: 'auto'}, el('b', {}, r.title.replace(/^ميتينج [\d :-]+/, '') || 'Meeting'), el('small', {dir: 'ltr'}, `${dayName(r.ts)}, ${clock(r.ts)}`)), el('div', {className: 'body', dir: 'auto'}, r.detail))) : [el('p', {className: 'empty'}, 'No meetings recorded yet.')]), older()],
  reports: () => [el('h2', {}, 'Daily reports'), el('p', {className: 'lead'}, 'Every day it writes up what got done and what is left.'), ...(rows.length ? thread(rows) : [el('p', {className: 'empty'}, 'The first report shows up here after the daily report time.')]), older()],
  control() {
    const s = info.status || {}, row = (h, p, c) => el('div', {className: 'setting'}, el('div', {}, el('b', {}, h), el('p', {}, p)), c);
    const pick = (key, value, opts, label) => el('select', {'aria-label': label, onchange: e => send({type: 'setting', key, value: e.target.value}, 'Changed')}, ...opts.map(([v, t]) => el('option', {value: v, selected: v === value}, t)));
    return [el('h2', {}, 'Control'),
      row('Stop current work', 'Stops any running request and any work on the laptop. What is already done stays.', el('button', {className: 'danger', onclick: () => send({type: 'stop'}, 'Stopping')}, 'Stop')),
      row('Call me now', s.calls ? 'Rings your phone.' : 'Calls are not set up.', el('button', {disabled: !s.calls, onclick: () => send({type: 'call', text: 'طلبت مكالمة من الداش بورد'}, 'Calling you')}, 'Call me')),
      row('Pause', 'Takes no new requests until you resume.', el('button', {'aria-pressed': String(!!s.paused), onclick: () => send({type: 'setting', key: 'paused', value: s.paused ? '' : '1'}, s.paused ? 'Resumed' : 'Paused')}, s.paused ? 'Resume' : 'Pause')),
      row('Thinking', 'Fast suits everyday questions. Deep is slower and better at hard work.', pick('model', s.model || '', [['', 'Standard'], ['fast', 'Fast'], ['smart', 'Deep']], 'Thinking')),
      row('Daily report time', 'Sent to you as a message and kept under Reports.', pick('report_hour', s.report_hour || '22', [['off', 'No report'], ...Array.from({length: 24}, (_, h) => [String(h), clock(new Date(2026, 0, 1, h).getTime())])], 'Report time')),
      row('Morning message', 'Yesterday\u2019s figures, new mail and what waits for you.', pick('brief_at', s.brief_at || '09:30', [['off', 'No message'], ...[5, 6, 7, 8, 9, 10, 11, 12].flatMap(h => ['00', '30'].map(m => [`${String(h).padStart(2, '0')}:${m}`, `${h}:${m} ${h < 12 ? 'am' : 'pm'}`]))], 'Morning message time')),
      s.voice ? row('Voice', `${s.voice} speaks in calls. ${s.voice_daily ? `${Math.max(0, s.voice_daily - s.voice_used)} of ${s.voice_daily} free calls are left today. ` : ''}If it cannot be used, the other voice takes over.`) : null,
      s.people ? el('h3', {}, 'Mail that rings') : null, s.people ? el('p', {className: 'lead'}, 'When one of these people writes to your Outlook, it calls you from 8 in the morning and reads it to you.') : null,
      s.people && s.people.length ? el('ul', {className: 'list'}, ...s.people.map(p => el('li', {}, el('div', {dir: 'auto'}, p.name, el('small', {dir: 'auto'}, p.match.join(', ')))))) : s.people ? el('p', {className: 'empty'}, 'Nobody yet. Say it in the chat or a call: “لو جه ميل من فلان كلمني”.') : null,
      s.health ? el('h3', {}, 'Health') : null, s.health ? el('p', {className: 'body', dir: 'auto'}, [['اللاب توب', 'Laptop'], ['مساحة السيرفر', 'Server disk space'], ['الداش بورد', 'Dashboard'], ['الصوت', 'Voice']].reduce((t, [a, b]) => t.replace(`${a}\n`, `${b}\n`).replace(new RegExp(`${a}$`), b).replace(`${a}:`, `${b}:`), s.health)) : null,
      el('h3', {}, 'Laptop'), el('p', {className: 'lead'}, s.role === 'pc' ? 'Alzengebari is running on the laptop itself, so it cannot answer while the laptop is off.' : s.laptop ? 'Connected and ready to work on your projects.' : 'Off. Work that needs it will wait.'),
      s.folders && s.folders.length ? el('ul', {className: 'list'}, ...s.folders.map(f => el('li', {}, el('div', {dir: 'ltr'}, f)))) : null,
      info.tasks.length ? el('ul', {className: 'list'}, ...info.tasks.map(t => el('li', {}, el('div', {dir: 'auto'}, t.text, el('small', {}, 'Waiting for the laptop')), el('button', {className: 'text', onclick: () => send({type: 'cancel_task', target: t.id}, 'Cancelled')}, 'Cancel')))) : null,
      el('h3', {}, 'Sign-in'), row('Sign out here', 'If this is not your device.', el('button', {onclick: async () => { await api('logout', {}); location.reload(); }}, 'Sign out')),
      row('Sign out everywhere', 'Anyone with the dashboard open will need a new link from your phone.', el('button', {className: 'danger', onclick: async () => { await api('logout', {all: true}); location.reload(); }}, 'Sign out all'))];
  },
};
function draw() {
  main.replaceChildren(...views[view]().filter(Boolean));
  document.querySelectorAll('nav a').forEach(a => a.hash === '#' + (view === 'reports' ? 'figures' : view) ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
}
function drawState() {
  const s = info.status, n = $('#state');
  n.className = alive() ? 'on' : 'off';
  n.textContent = !s ? 'Not connected to the dashboard yet' : !alive() ? `Offline since ${clock(info.seen * 1000)}`
    : s.paused ? 'Paused' : s.in_call ? 'On a call with you' : s.busy || s.laptop_busy ? 'Working on your request'
    : s.role === 'pc' ? 'Awake on the laptop' : s.laptop ? 'Awake, laptop connected' : 'Awake, laptop off';
}
const typing = () => main.contains(document.activeElement) && /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName);
async function refresh() {
  try {
    const old = JSON.stringify([info && info.facts, info && info.reminders, info && info.tasks, info && info.status, info && info.figures]);
    info = await api('overview'); drawState();
    let changed = old !== JSON.stringify([info.facts, info.reminders, info.tasks, info.status, info.figures]);
    if (view === 'day' && !words && !filter) {
      const fresh = await api('log?' + new URLSearchParams(rows.length ? {after: rows[0].id} : {}));
      if (fresh.length) { rows = fresh.concat(rows); changed = true; }
      else if (view === 'day') changed = false;
    }
    if (changed && !typing()) draw();
  } catch (e) { if (e.message !== 'signed out') { $('#state').className = 'off'; $('#state').textContent = 'No connection to the dashboard'; } }
}
async function go() {
  view = views[location.hash.slice(1)] ? location.hash.slice(1) : 'day';
  if (view === 'day' || KIND[view]) await load();
  draw(); scrollTo(0, 0);
}
addEventListener('hashchange', go);
$('#say').addEventListener('submit', async e => {
  e.preventDefault(); const t = $('#words');
  if (t.value.trim() && await send({type: 'ask', text: t.value}, 'Got it. The reply will show here and on your phone')) { t.value = ''; }
});
$('#words').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && matchMedia('(pointer:fine)').matches) { e.preventDefault(); $('#say').requestSubmit(); } });
(async () => { info = await api('overview'); drawState(); await go(); setInterval(() => { if (!document.hidden) refresh(); }, 4000); })().catch(() => { $('#state').textContent = 'The dashboard is not responding. Reload the page.'; });
