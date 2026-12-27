'use strict';
// Frontend logic: renders backend events and sends the user's commands.
const tauri = window.__TAURI__;
const { invoke } = tauri.core;
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const CHECKS = ['open_folder', 'write_tags', 'write_thumbnail', 'quick_use_prefs'];
const FIELDS = ['audio_path', 'video_path', 'mp3_bitrate', 'cookies_browser'];

// Everything needed to redraw the texts, e.g. after a language change.
const state = {
  lang: 'en', cfg: {}, status: { key: 'status_ready' }, title: null, plStatus: { key: 'pl_status_none' },
  streams: { v: null, a: null, placeholder: 'ph_analyse' }, busy: {}, paused: false, cancelling: false,
  versions: null, stderr: [],
  // Language choice of the single video: what it has, the template's pick, the user's pick.
  tracks: null, preset: null, pick: null, useTemplate: true,
};

/* ---------- translation ---------- */
// Translate a text: string, list, or {key, params} (may be nested).
function tr(x) {
  if (x == null) return '';
  if (Array.isArray(x)) return x.map(tr).join('');
  if (typeof x !== 'object') return String(x);
  if (x.lang) return languageLabel(x.lang);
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
  $$('[data-tip]').forEach((el) => { el.title = t(el.dataset.tip); });
  $('#settings').title = t('dlg_settings_title');
  $('#settings').setAttribute('aria-label', $('#settings').title);
  $('#status').textContent = tr(state.status);
  $('#videotitle').textContent = tr(state.title);
  $('#plstatus').textContent = tr(state.plStatus);
  fillStream($('#vstream'), state.streams.v, 'no_video');
  fillStream($('#astream'), state.streams.a, 'no_audio');
  renderTracks();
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

/* ---------- audio tracks and subtitles of the analysed video ---------- */
// The user's own choice starts as a copy of what the template would take.
function pickFromPreset() {
  const { audio, subs } = state.preset;
  state.pick = { audio: [...audio], subs: [...subs], sub_mode: state.cfg.pref_subs_mode === 'srt' ? 'srt' : 'embed' };
}

// Forget the tracks (no video analysed).
function resetTracks() {
  Object.assign(state, { tracks: null, preset: null, pick: null, useTemplate: true });
  $('#subsearch').value = '';
}

// One checkbox per track; 'field' is the list in state.pick that it changes.
function trackBox(field, value, text, checked) {
  const box = el('input', { type: 'checkbox', checked, value });
  box.onchange = () => {
    const list = state.pick[field].filter((v) => v !== value);
    state.pick[field] = box.checked ? [...list, value] : list;
  };
  return el('label', {}, box, el('span', { textContent: text, dir: 'auto' }));
}

function renderTracks() {
  const { tracks, preset, useTemplate } = state;
  $('#use_template').checked = useTemplate;
  $('#use_template').disabled = !tracks;
  $('#trackbox').disabled = $('#subbox').disabled = !tracks || useTemplate;
  $('#subsearch').disabled = !tracks;
  $('#subsearch').placeholder = t('ph_language');
  if (!tracks) {
    $('#atracks').replaceChildren(el('p', { className: 'hint', textContent: t('ph_analyse') }));
    $('#stracks').replaceChildren();
    $('#submode').replaceChildren();
    $('#trackhint').textContent = '';
    return;
  }
  const chosen = useTemplate ? preset : state.pick;
  const kind = (k) => (k ? ` – ${t(`kind_${k}`)}` : '');
  $('#atracks').replaceChildren(...tracks.audio.map((track) => trackBox('audio', track.code,
    (track.code ? languageLabel(track.code) : t('lang_original')) + (track.code ? kind(track.kind) : ''),
    chosen.audio.includes(track.code))));

  // Ticked ones first, so they are visible in a list of 150 translations.
  const subs = [...tracks.subs].sort((a, b) => chosen.subs.includes(b.id) - chosen.subs.includes(a.id));
  const query = $('#subsearch').value.trim().toLowerCase();
  const lines = subs.map((s) => trackBox('subs', s.id, languageLabel(s.code) + kind(s.kind), chosen.subs.includes(s.id)))
    .filter((line) => line.textContent.toLowerCase().includes(query));
  $('#stracks').replaceChildren(...(tracks.subs.length ? lines
    : [el('p', { className: 'hint', textContent: t('no_subs') })]));

  const mode = useTemplate ? (state.cfg.pref_subs_mode === 'srt' ? 'srt' : 'embed') : state.pick.sub_mode;
  $('#submode').replaceChildren(subtitleMode('single_subs_mode', mode, (m) => { state.pick.sub_mode = m; }));

  const names = (codes) => codes.map((c) => (c === 'orig' ? t('lang_original') : languageLabel(c))).join(', ');
  $('#trackhint').textContent = !useTemplate ? '' : [
    preset.missing_audio.length ? t('missing_audio', { langs: names(preset.missing_audio) }) : '',
    preset.missing_subs.length ? t('missing_subs', { langs: names(preset.missing_subs) }) : '',
  ].filter(Boolean).join('\n');
}

// Select the stream of the default audio track in the stream dropdown.
function selectDefaultStream() {
  const code = state.preset?.default_audio;
  const stream = state.streams.a?.find((s) => s.lang === code);
  if (stream) $('#astream').value = stream.id;
}

// The choice sent with a download of the single video.
function languageChoice() {
  if (!state.tracks) return null;
  if (state.useTemplate) return { template: true };
  const { audio, subs, sub_mode: mode } = state.pick;
  // Without a video file there is nothing to embed into.
  return { audio, subs, sub_mode: $('#novideo').checked ? 'srt' : mode };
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
  Dialog.reset();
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
  analysis({ title, video, audio, playlist, open, tracks, preset }) {
    state.title = title;
    if (video) state.streams = { v: video, a: audio, placeholder: 'ph_analyse' };
    else if (playlist) state.streams = { v: null, a: null, placeholder: 'ph_playlist' };
    resetTracks();
    if (tracks) { Object.assign(state, { tracks, preset }); pickFromPreset(); }
    open.forEach((s) => { $(`#sec-${s}`).open = true; });
    $('#vstream').value = '';
    render();
    if (video) { $('#vstream').selectedIndex = 0; $('#astream').selectedIndex = 0; selectDefaultStream(); }
  },
  preset({ preset }) {                    // the settings were changed after the analysis
    if (!state.tracks) return;
    state.preset = preset;
    if (state.useTemplate) { pickFromPreset(); selectDefaultStream(); }
    render();
  },
  pl_status({ msg }) { state.plStatus = msg; $('#plstatus').textContent = tr(msg); },
  dialog({ title, body, open_folder: folder, files }) {
    notify(title.key, body, () => folder && openFolder(folder, files));
  },
  ask(m) {
    const reply = (result) => send('reply', { ask_id: m.ask_id, result });
    const kinds = {
      playlist: () => new PlaylistDialog(m, reply),
      multiurl: () => new MultiUrlDialog(m, reply),
      continue: () => new Confirm(t('msg_error_at_url', { u: m.url, err: m.error }), reply),
    };
    kinds[m.kind]().open();
  },
  log({ line }) { log(line); },
  restart_required({ msg }) {
    Dialog.reset();                       // queued questions of the old backend are obsolete
    notify('title_note', [msg], startBackend);
  },
  fatal({ error }) { notify('title_error', [error]); },
};

// Append to the log box, keeping the last 20,000 characters.
function log(line) {
  const box = $('#log');
  box.textContent = `${box.textContent}${line}\n`.slice(-20000);
  box.scrollTop = box.scrollHeight;
}

// Message box with an OK button; 'after' runs when it is closed.
const notify = (titleKey, body, after) => new Notice(titleKey, body, after).open();

/* ---------- user actions ---------- */
// Open a folder; with files, select them in the file manager.
const openFolder = (path, files = []) => invoke('open_folder', { path, files })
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

// Controls that follow from the lists in dialogs.js.
function build() {
  $('.quick').append(...MODES.map((mode) => {
    const b = el('button', { className: `${mode.split('_')[0]} job` });
    b.dataset.mode = mode;
    b.dataset.t = `qd_btn_${mode}`;       // the text is set by render()
    return b;
  }));
  $('#mp3_bitrate').append(...BITRATES.map((b) => new Option(b)));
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
    resetTracks();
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
    languages: languageChoice(),
  });
  $('#use_template').onchange = (e) => {
    state.useTemplate = e.target.checked;
    if (!state.useTemplate) pickFromPreset();
    render();
  };
  $('#subsearch').oninput = renderTracks;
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
  $('#settings').onclick = () => new SettingsDialog().open();
  $('#language').onchange = (e) => {
    state.lang = e.target.value;
    render();
    if (state.versions) events.versions({ versions: state.versions });
    saveConfig({ language: state.lang });
  };
  $('#theme').onchange = (e) => { applyTheme(); saveConfig({ theme: e.target.value }); };
  FIELDS.forEach((k) => { $(`#${k}`).onchange = (e) => saveConfig({ [k]: e.target.value.trim() }); });
  CHECKS.forEach((k) => { $(`#${k}`).onchange = (e) => saveConfig({ [k]: e.target.checked }); });
  $$('#sec-adv input[type=radio]').forEach((r) => {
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
  build();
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
