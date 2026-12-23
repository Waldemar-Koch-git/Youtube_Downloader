'use strict';
// Frontend logic: renders backend events and sends the user's commands.
const tauri = window.__TAURI__;
const { invoke } = tauri.core;
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const MODES = ['audio_mp3', 'audio_opus', 'video_mp4_m4a', 'video_mp4', 'video_best'];
const BITRATES = ['320', '256', '192', '160', '128', '96', '64'];
const CHECKS = ['open_folder', 'write_tags', 'write_thumbnail'];
const FIELDS = ['audio_path', 'video_path', 'mp3_bitrate', 'cookies_browser'];

// Everything needed to redraw the texts, e.g. after a language change.
const state = {
  lang: 'en', cfg: {}, status: { key: 'status_ready' }, title: null, plStatus: { key: 'pl_status_none' },
  streams: { v: null, a: null, placeholder: 'ph_analyse' }, busy: {}, paused: false, cancelling: false,
  versions: null, stderr: [],
};

/* ---------- translation ---------- */
// Translate a text: string, list, or {key, params} (may be nested).
function tr(x) {
  if (x == null) return '';
  if (Array.isArray(x)) return x.map(tr).join('');
  if (typeof x !== 'object') return String(x);
  const text = I18N[state.lang][x.key] ?? I18N.en[x.key] ?? x.key;
  return text.replace(/\{(\w+)\}/g, (m, name) =>
    (x.params && name in x.params ? tr(x.params[name]) : m));
}
// Shortcut: translate by key.
const t = (key, params) => tr({ key, params });

// Redraw all translatable parts of the page.
function render() {
  document.documentElement.lang = state.lang;
  document.documentElement.dir = state.lang === 'fa' ? 'rtl' : 'ltr';
  $$('[data-t]').forEach((el) => { el.textContent = t(el.dataset.t); });
  $('#status').textContent = tr(state.status);
  $('#videotitle').textContent = tr(state.title);
  $('#plstatus').textContent = tr(state.plStatus);
  fillStream($('#vstream'), state.streams.v, 'no_video');
  fillStream($('#astream'), state.streams.a, 'no_audio');
  $('#pause').textContent = t(state.paused ? 'resume_btn' : 'pause_btn');
  $('#cancel').textContent = t(state.cancelling ? 'btn_force_stop' : 'cancel_btn');
}

// Fill a stream dropdown and keep the previous choice if possible.
function fillStream(select, list, noneKey) {
  const previous = select.value;
  const options = list
    ? [...list.map((f) => new Option(f.label, f.id)), new Option(t(noneKey), '')]
    : [new Option(t(state.streams.placeholder), '')];
  select.replaceChildren(...options);
  if (options.some((o) => o.value === previous)) select.value = previous;
}

// Show a new status line.
const setStatus = (msg) => { state.status = msg; $('#status').textContent = tr(msg); };

// Update the progress bar; percent === null means "duration unknown".
function setProgress(percent, label) {
  $('#track').classList.toggle('busy', percent === null);
  if (percent !== null) {
    $('#fill').style.width = `${percent}%`;
    $('#track').setAttribute('aria-valuenow', Math.round(percent));
  }
  if (label !== undefined) $('#pct').textContent = label;
}

/* ---------- backend ---------- */
// Send one command to the backend.
function send(cmd, data = {}) {
  return invoke('send', { line: JSON.stringify({ cmd, ...data }) })
    .catch((e) => notify('title_error', [t('msg_backend_stopped', { e: String(e) })]));
}

// (Re)start the Python process and initialise it.
async function startBackend() {
  state.stderr = [];
  dialogs.length = 0;
  if ($('#dlg').open) $('#dlg').close();
  try {
    await invoke('start_backend');
    await send('init');
  } catch (e) {
    notify('title_error', [String(e)]);
  }
}

// The URLs entered in the text box.
const urls = () => $('#urls').value.split(/\r?\n/).map((l) => l.trim()).filter((l) => l.startsWith('http'));

// One handler per backend event.
const events = {
  ready({ config, platform }) {
    state.cfg = config;
    state.lang = I18N[config.language] ? config.language : 'en';
    $('#language').value = state.lang;
    $('#theme').value = config.theme;
    applyTheme();
    FIELDS.forEach((k) => { $(`#${k}`).value = config[k]; });
    CHECKS.forEach((k) => { $(`#${k}`).checked = config[k]; });
    ['video_format', 'audio_format'].forEach((k) => {
      const radio = $(`input[name=${k}][value="${config[k]}"]`);
      if (radio) radio.checked = true;
    });
    $('#cookies_browser option:last-child').disabled = platform !== 'darwin';
    toggleBitrate();
    render();
  },
  versions({ versions }) {
    state.versions = versions;
    $('#appver').textContent = `v${versions.app}`;
    document.title = t('window_title', { v: versions.app });
    tauri.window.getCurrentWindow().setTitle(document.title);
    $('#versions').textContent = Object.entries(versions).filter(([k]) => k !== 'app')
      .map(([k, v]) => `${k === 'python' ? 'Python' : k} ${v}`).join('  |  ');
  },
  busy(b) {
    state.busy = b;
    const any = b.download || b.info || b.update;
    if (!b.download) state.paused = false;
    if (!any) { state.cancelling = false; setProgress(Number($('#track').getAttribute('aria-valuenow')) || 0); }
    $('#pause').disabled = !b.download;
    $('#cancel').disabled = !any;
    $$('.job').forEach((el) => { el.disabled = !!(b.download || b.update); });
    $$('#analyze, #pledit').forEach((el) => { el.disabled = !!(b.info || b.update); });
    $$('#update, #reset').forEach((el) => { el.disabled = !!any; });
    render();
  },
  status({ msg, reset }) { setStatus(msg); if (reset) setProgress(0, ''); },
  progress({ percent, label, status }) {
    setProgress(percent, label);
    if (status && !state.paused) setStatus(status);
  },
  analysis({ title, video, audio, playlist, open }) {
    state.title = title;
    if (video) state.streams = { v: video, a: audio, placeholder: 'ph_analyse' };
    else if (playlist) state.streams = { v: null, a: null, placeholder: 'ph_playlist' };
    open.forEach((s) => { $(`#sec-${s}`).open = true; });
    $('#vstream').value = '';
    render();
    if (video) { $('#vstream').selectedIndex = 0; $('#astream').selectedIndex = 0; }
  },
  pl_status({ msg }) { state.plStatus = msg; $('#plstatus').textContent = tr(msg); },
  dialog({ title, body, open_folder: folder }) {
    notify(title.key, body, () => folder && openFolder(folder));
  },
  ask(m) {
    const reply = (result) => send('reply', { ask_id: m.ask_id, result });
    ({ playlist: askPlaylist, multiurl: askMultiUrl, continue: askContinue })[m.kind](m, reply);
  },
  log({ line }) { log(line); },
  restart_required({ msg }) { notify('title_note', [msg], startBackend, true); },
  fatal({ error }) { notify('title_error', [error]); },
};

// Append to the log box, keeping the last 20,000 characters.
function log(line) {
  const box = $('#log');
  box.textContent = `${box.textContent}${line}\n`.slice(-20000);
  box.scrollTop = box.scrollHeight;
}

/* ---------- dialogs: one at a time ---------- */
const dialogs = [];
// Queue a dialog; build(dlg, done) fills it and returns the Escape action.
function showDialog(build) {
  dialogs.push(build);
  if (dialogs.length === 1) nextDialog();
}
// Show the first queued dialog.
function nextDialog() {
  const dlg = $('#dlg');
  dlg.replaceChildren();
  let finished = false;
  const done = (after) => {
    if (finished) return;
    finished = true;
    dlg.close();
    dialogs.shift();
    if (after) after();
    if (dialogs.length) nextDialog();
  };
  const onEscape = dialogs[0](dlg, done);
  dlg.oncancel = (e) => { e.preventDefault(); done(onEscape); };
  dlg.showModal();
}

// Titles and messages can contain text from the internet: textContent only.
// Create a DOM element with properties and children.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}
// Translated button.
const button = (key, onclick, className = '') => el('button', { textContent: t(key), onclick, className });
const actions = (...buttons) => el('div', { className: 'row actions' }, ...buttons);

// Message with OK button; "first" discards the queued dialogs.
function notify(titleKey, body, after, first) {
  const build = (dlg, done) => {
    dlg.append(el('h3', { textContent: t(titleKey) }),
      el('p', { textContent: tr(body), dir: 'auto' }),
      actions(button('btn_ok', () => done(after), 'primary')));
    return after;
  };
  if (first) dialogs.length = 0;
  showDialog(build);
}

// After a failed download: continue or stop?
function askContinue({ url, error }, reply) {
  showDialog((dlg, done) => {
    dlg.append(el('h3', { textContent: t('title_error') }),
      el('p', { textContent: t('msg_error_at_url', { u: url, err: error }) }),
      actions(button('btn_no', () => done(() => reply(false))),
        button('btn_yes', () => done(() => reply(true)), 'primary')));
    return () => reply(false);
  });
}

// Mode and bitrate selection; bitrate '0' means maximum.
function settingsBox(mode, bitrate, useMax) {
  const modeSelect = el('select', {}, ...MODES.map((m) => new Option(t(`mode_${m}`), m)));
  modeSelect.value = mode;
  const rate = el('select', {}, ...BITRATES.map((b) => new Option(`${b} kbps`, b)));
  rate.value = BITRATES.includes(bitrate) ? bitrate : '320';
  const kind = el('select', {}, new Option(t('radio_fixed_bitrate'), 'fixed'), new Option(t('radio_max_bitrate'), 'max'));
  kind.value = useMax || !BITRATES.includes(bitrate) ? 'max' : 'fixed';
  const label = el('span');
  const row = el('div', { className: 'row' }, label, kind, rate);
  const sync = () => {
    row.hidden = !modeSelect.value.startsWith('audio');
    label.textContent = t(modeSelect.value === 'audio_mp3' ? 'lbl_mp3_bitrate' : 'lbl_opus_bitrate');
    rate.disabled = kind.value === 'max';
  };
  modeSelect.onchange = kind.onchange = sync;
  sync();
  const node = el('fieldset', {}, el('legend', { textContent: t('dlg_cfg_frame_title') }),
    el('div', { className: 'row' }, el('span', { textContent: t('lbl_mode') }), modeSelect), row);
  return { node, values: () => ({ mode: modeSelect.value, bitrate: kind.value === 'max' ? '0' : rate.value }) };
}

// Searchable checkbox list with select all / none / invert.
function selection(rows) {
  const list = el('div', { className: 'list' });
  const items = rows.map((r) => {
    const box = el('input', { type: 'checkbox', checked: r.checked });
    const line = el('label', { className: r.cls || '' }, box,
      el('span', { textContent: r.text, dir: 'auto' }), el('small', { textContent: r.side || '' }));
    list.append(line);
    return { box, line, ...r };
  });
  const count = el('span');
  const visible = el('span', { className: 'hint' });
  const update = () => {
    count.textContent = t('n_of_total_selected', { n: items.filter((i) => i.box.checked).length, total: items.length });
  };
  const set = (fn) => () => { items.forEach((i) => { i.box.checked = fn(i); }); update(); };
  const search = el('input', { type: 'search' });
  search.oninput = () => {
    const q = search.value.toLowerCase();
    let n = 0;
    items.forEach((i) => { i.line.hidden = !i.text.toLowerCase().includes(q); n += !i.line.hidden; });
    visible.textContent = q ? t('filter_visible', { visible: n, total: items.length }) : '';
  };
  list.onchange = update;
  update();
  const tools = el('div', { className: 'row' }, button('sel_all', set(() => true)), button('sel_none', set(() => false)),
    button('sel_invert', set((i) => !i.box.checked)), count);
  const searchRow = el('div', { className: 'row' }, el('span', { textContent: t('search_label') }), search, visible);
  return {
    nodes: [searchRow, tools, list], tools, set,
    chosen: () => items.flatMap((i, n) => (i.box.checked ? [n] : [])),
  };
}

// Dialog for choosing playlist entries.
function askPlaylist(m, reply) {
  showDialog((dlg, done) => {
    const rows = m.entries.map((e, i) => {
      const icons = (e.done.includes('audio') ? ' 🎵' : '') + (e.done.includes('video') ? ' 🎬' : '');
      const secs = Math.round(e.duration || 0);
      const time = secs ? `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, '0')}` : '';
      return {
        text: `${i + 1}.  ${e.title || t('entry_default_title', { i: i + 1 })}`
          + (e.unavailable ? t('entry_unavailable_suffix') : icons),
        side: time, unavailable: e.unavailable,
        cls: e.unavailable ? 'bad' : icons ? 'done' : '',
        checked: m.checked ? m.checked.includes(i) : !e.unavailable && !icons,
      };
    });
    const sel = selection(rows);
    sel.tools.append(button('sel_only_downloadable', sel.set((i) => !i.unavailable)));
    const settings = settingsBox(m.mode, m.bitrate, true);
    const doneCount = m.entries.filter((e) => e.done.length && !e.unavailable).length;
    const cancel = () => reply({ ok: false, checked: sel.chosen() });
    const ok = () => {
      const indices = sel.chosen();
      if (!indices.length) { error.textContent = t('msg_select_one_entry'); return; }
      done(() => reply({ ok: true, indices, checked: indices, ...settings.values() }));
    };
    const error = el('p', { className: 'hint' });
    dlg.append(
      el('h3', { textContent: t('dlg_playlist_title', { prefix: t('pl_title_prefix', { t: m.title || t('pl_title_unknown') }) }) }),
      el('p', { textContent: t('pl_header_count', { n: m.entries.length }) + (doneCount ? t('pl_header_done', { n: doneCount }) : '') }),
      ...sel.nodes, settings.node, error,
      actions(button('btn_dialog_cancel', () => done(cancel)), button('btn_remember_selection', ok, 'primary')));
    return cancel;
  });
}

// Dialog shown for a quick download of several URLs.
function askMultiUrl(m, reply) {
  showDialog((dlg, done) => {
    const sel = selection(m.urls.map((u) => ({ text: u, checked: true })));
    const settings = settingsBox(m.mode, m.bitrate, false);
    const error = el('p', { className: 'hint' });
    const ok = () => {
      const chosen = sel.chosen().map((i) => m.urls[i]);
      if (!chosen.length) { error.textContent = t('msg_select_one_url'); return; }
      done(() => reply({ urls: chosen, ...settings.values() }));
    };
    dlg.append(el('h3', { textContent: t('dlg_multi_title') }),
      el('p', { textContent: t('multi_url_header', { n: m.urls.length }) }),
      ...sel.nodes, settings.node, error,
      actions(button('btn_dialog_cancel', () => done(() => reply(null))), button('btn_start_download', ok, 'primary')));
    return () => reply(null);
  });
}

/* ---------- user actions ---------- */
// Open a folder or reveal a file in the file manager.
const openFolder = (path) => invoke('open_folder', { path })
  .catch(() => notify('title_cannot_open', [{ key: 'msg_no_file_manager' }]));

// Keep changed settings and pass them to the backend.
function saveConfig(values) {
  Object.assign(state.cfg, values);
  return send('config', { values });
}
// Apply the theme chosen in the dropdown.
const applyTheme = () => setTheme($('#theme').value);
// The bitrate choice is only relevant for MP3.
function toggleBitrate() {
  $('#bitratebox').hidden = $('input[name=audio_format]:checked')?.value !== 'mp3';
}
// Open the sections that fit the entered URL.
function openSectionsForUrls() {
  const list = urls();
  if (list.length > 1) $('#sec-pl').open = true;
  if (list.length !== 1) return;
  const video = list[0].includes('watch?v=') || list[0].includes('youtu.be/');
  const playlist = /[?&]list=/.test(list[0]);
  if (video) $('#sec-adv').open = true;
  if (playlist) $('#sec-pl').open = true;
}
// Send a command with the URLs, or complain if there are none.
function needUrls(cmd, data, message = 'msg_no_url_entered') {
  if (!urls().length) return notify('title_error', [{ key: message }]);
  return send(cmd, { urls: urls(), ...data });
}

// Connect all controls with their actions.
function wire() {
  $('#urls').oninput = openSectionsForUrls;
  $('#paste').onclick = async () => {
    try {
      const text = (await tauri.clipboardManager.readText()).trim();
      const box = $('#urls');
      box.value += `${box.value && !box.value.endsWith('\n') ? '\n' : ''}${text}\n`;
      setStatus({ key: 'status_link_pasted' });
      openSectionsForUrls();
    } catch (e) {
      notify('title_error', [{ key: 'msg_clipboard_empty', params: { e: String(e) } }]);
    }
  };
  $('#clear').onclick = () => {
    $('#urls').value = '';
    state.title = null;
    state.streams = { v: null, a: null, placeholder: 'ph_analyse' };
    state.plStatus = { key: 'pl_status_none' };
    state.status = { key: 'status_fields_cleared' };
    setProgress(0, '');
    render();
    send('clear');
  };
  $('#analyze').onclick = () => needUrls('analyze', {}, 'msg_no_valid_url');
  $$('.quick button').forEach((b) => { b.onclick = () => needUrls('quick', { mode: b.dataset.mode }); });
  $('#pledit').onclick = () => send('playlist_edit', { urls: urls() });
  $('#pldownload').onclick = () => send('playlist_download', { urls: urls() });
  $('#custom').onclick = () => needUrls('custom', {
    video_id: $('#novideo').checked ? null : $('#vstream').value || null,
    audio_id: $('#noaudio').checked ? null : $('#astream').value || null,
  });
  $('#pause').onclick = () => {
    state.paused = !state.paused;
    send(state.paused ? 'pause' : 'resume');
    setStatus({ key: state.paused ? 'status_paused' : 'status_resuming' });
    render();
  };
  $('#cancel').onclick = () => {
    if (state.cancelling) return startBackend();   // second click: kill and restart
    state.cancelling = true;
    state.paused = false;
    setStatus({ key: 'status_cancelling' });
    render();
    return send('cancel');
  };
  $('#update').onclick = () => { $('#sec-log').open = true; send('update'); };
  $('#reset').onclick = () => send('reset_packages');
  $('#importcfg').onclick = async () => {
    const path = await tauri.dialog.open({ filters: [{ name: 'yt_d_config', extensions: ['txt'] }] });
    if (path) send('import_config', { path });
  };
  $('#language').onchange = (e) => {
    state.lang = e.target.value;
    render();
    if (state.versions) events.versions({ versions: state.versions });
    saveConfig({ language: state.lang });
  };
  $('#theme').onchange = (e) => { applyTheme(); saveConfig({ theme: e.target.value }); };
  FIELDS.forEach((k) => { $(`#${k}`).onchange = (e) => saveConfig({ [k]: e.target.value.trim() }); });
  CHECKS.forEach((k) => { $(`#${k}`).onchange = (e) => saveConfig({ [k]: e.target.checked }); });
  $$('input[type=radio]').forEach((r) => {
    r.onchange = () => { saveConfig({ [r.name]: r.value }); toggleBitrate(); };
  });
  $$('[data-browse]').forEach((b) => {
    b.onclick = async () => {
      const kind = b.dataset.browse;
      const path = await tauri.dialog.open({
        directory: true, defaultPath: $(`#${kind}_path`).value,
        title: t('browse_dialog_title', { kind: kind === 'audio' ? 'Audio' : 'Video' }),
      });
      if (path) { $(`#${kind}_path`).value = path; saveConfig({ [`${kind}_path`]: path }); }
    };
  });
  $$('[data-open]').forEach((b) => {
    b.onclick = () => {
      const path = $(`#${b.dataset.open}_path`).value.trim();
      if (!path) return notify('title_no_path', [{ key: 'msg_no_dest_path' }]);
      return openFolder(path);
    };
  });
}

// Register the backend listeners and start the backend.
async function main() {
  wire();
  render();
  await tauri.event.listen('backend', ({ payload }) => {
    let message;
    try { message = JSON.parse(payload); } catch { return log(payload); }
    return events[message.event]?.(message);
  });
  await tauri.event.listen('backend-log', ({ payload }) => {
    state.stderr = [...state.stderr, payload].slice(-5);
    log(payload);
  });
  await tauri.event.listen('backend-exit', () => {
    events.busy({});
    notify('title_error', [t('msg_backend_stopped', { e: `\n${state.stderr.join('\n')}` })], startBackend);
  });
  await startBackend();
}
main();
