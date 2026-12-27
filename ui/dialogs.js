'use strict';
// Modal dialogs, one class per kind. Uses t() and tr() from main.js.
//
//   Dialog                  queue, title, buttons, Escape key
//     Notice                message with OK
//     Confirm               yes / no question
//     ChoiceDialog          checkbox list + mode/bitrate settings
//       PlaylistDialog      entries of a playlist
//       MultiUrlDialog      several URLs of a quick download
//     SettingsDialog        general settings: preferred languages
//
//   LanguageSelect          dropdown that can be searched by typing

const MODES = ['audio_mp3', 'audio_opus', 'video_mp4_m4a', 'video_mp4', 'video_best'];
const BITRATES = ['320', '256', '192', '160', '128', '96', '64'];

/* ---------- building blocks ---------- */
// Titles and messages can contain text from the internet: textContent only.
// Create a DOM element with properties and children.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}
// Translated button.
const button = (key, onclick, className = '') => el('button', { textContent: t(key), onclick, className });
const row = (...children) => el('div', { className: 'row' }, ...children);
const bitrateOptions = () => BITRATES.map((b) => new Option(`${b} kbps`, b));

// Mode and bitrate selection; bitrate '0' means maximum.
class SettingsBox {
  constructor(mode, bitrate, useMax) {
    const known = BITRATES.includes(bitrate);
    this.mode = el('select', {}, ...MODES.map((m) => new Option(t(`mode_${m}`), m)));
    this.mode.value = mode;
    this.rate = el('select', {}, ...bitrateOptions());
    this.rate.value = known ? bitrate : '320';
    this.kind = el('select', {}, new Option(t('radio_fixed_bitrate'), 'fixed'), new Option(t('radio_max_bitrate'), 'max'));
    this.kind.value = useMax || !known ? 'max' : 'fixed';
    this.label = el('span');
    this.rateRow = row(this.label, this.kind, this.rate);
    this.mode.onchange = this.kind.onchange = () => this.sync();
    this.sync();
    this.node = el('fieldset', {}, el('legend', { textContent: t('dlg_cfg_frame_title') }),
      row(el('span', { textContent: t('lbl_mode') }), this.mode), this.rateRow);
  }

  // The bitrate row only applies to audio modes.
  sync() {
    this.rateRow.hidden = !this.mode.value.startsWith('audio');
    this.label.textContent = t(this.mode.value === 'audio_mp3' ? 'lbl_mp3_bitrate' : 'lbl_opus_bitrate');
    this.rate.disabled = this.kind.value === 'max';
  }

  values() {
    return { mode: this.mode.value, bitrate: this.kind.value === 'max' ? '0' : this.rate.value };
  }
}

// Searchable checkbox list with select all / none / invert.
class CheckList {
  constructor(rows) {
    const list = el('div', { className: 'list' });
    this.items = rows.map((r) => {
      const box = el('input', { type: 'checkbox', checked: r.checked });
      const line = el('label', { className: r.cls || '' }, box,
        el('span', { textContent: r.text, dir: 'auto' }), el('small', { textContent: r.side || '' }));
      list.append(line);
      return { box, line, ...r };
    });
    this.count = el('span');
    this.visible = el('span', { className: 'hint' });
    const search = el('input', { type: 'search' });
    search.oninput = () => this.filter(search.value.toLowerCase());
    list.onchange = () => this.update();
    this.tools = row(button('sel_all', () => this.select(() => true)),
      button('sel_none', () => this.select(() => false)),
      button('sel_invert', () => this.select((i) => !i.box.checked)), this.count);
    this.nodes = [row(el('span', { textContent: t('search_label') }), search, this.visible), this.tools, list];
    this.update();
  }

  // Tick exactly the items for which the test is true.
  select(test) {
    this.items.forEach((i) => { i.box.checked = test(i); });
    this.update();
  }

  update() {
    this.count.textContent = t('n_of_total_selected',
      { n: this.items.filter((i) => i.box.checked).length, total: this.items.length });
  }

  filter(query) {
    this.items.forEach((i) => { i.line.hidden = !i.text.toLowerCase().includes(query); });
    this.visible.textContent = query
      ? t('filter_visible', { visible: this.items.filter((i) => !i.line.hidden).length, total: this.items.length })
      : '';
  }

  // Positions of the ticked items.
  chosen() {
    return this.items.flatMap((i, n) => (i.box.checked ? [n] : []));
  }
}

/* ---------- languages ---------- */
// "Deutsch (German)": the own name plus the name in the language of the interface.
function languageLabel(code) {
  const own = LANGUAGES[code] || code;
  try {
    const local = new Intl.DisplayNames([state.lang], { type: 'language' }).of(code);
    return local && local.toLowerCase() !== own.toLowerCase() ? `${own} (${local})` : own;
  } catch { return own; }
}

// Dropdown with a text field; typing filters the entries. options: [[value, label]].
class LanguageSelect {
  static count = 0;

  constructor(options, value, onchange) {
    const id = `combo${LanguageSelect.count += 1}`;
    Object.assign(this, { options, onchange, value, active: 0 });
    this.input = el('input', { autocomplete: 'off', spellcheck: false, placeholder: t('ph_language') });
    this.list = el('ul', { className: 'combo-list', id, hidden: true });
    this.input.setAttribute('role', 'combobox');
    this.input.setAttribute('aria-controls', id);
    this.list.setAttribute('role', 'listbox');
    this.node = el('div', { className: 'combo' }, this.input, this.list);
    this.input.onfocus = () => { this.input.select(); this.show(''); };
    this.input.onclick = () => { this.input.select(); if (this.list.hidden) this.show(''); };
    this.input.oninput = () => this.show(this.input.value);
    this.input.onblur = () => this.hide();
    this.input.onkeydown = (e) => this.key(e);
    this.list.onmousedown = (e) => e.preventDefault();   // its scroll bar keeps the list open
    this.follow = (e) => { if (e.target !== this.list) this.place(); };
    this.hide();
  }

  // The list floats below the field (above it if there is more room there), so the
  // dialog keeps its height.
  place() {
    const field = this.input.getBoundingClientRect();
    const below = window.innerHeight - field.bottom - 12;
    const above = field.top - 12;
    const up = below < 180 && above > below;
    Object.assign(this.list.style, {
      left: `${field.left}px`,
      width: `${field.width}px`,
      top: up ? 'auto' : `${field.bottom + 4}px`,
      bottom: up ? `${window.innerHeight - field.top + 4}px` : 'auto',
      maxHeight: `${Math.min(220, up ? above : below)}px`,
    });
  }

  show(query) {
    const words = query.trim().toLowerCase();
    this.matches = this.options.filter(([v, label]) => `${label} ${v}`.toLowerCase().includes(words));
    this.active = Math.max(0, this.matches.findIndex(([v]) => v === this.value && !words));
    this.list.replaceChildren(...this.matches.map(([v, label]) => {
      const item = el('li', { textContent: label, dir: 'auto' });
      item.setAttribute('role', 'option');
      item.onmousedown = (e) => { e.preventDefault(); this.pick(v); };
      return item;
    }));
    this.list.hidden = false;
    this.input.setAttribute('aria-expanded', 'true');
    this.place();
    window.addEventListener('scroll', this.follow, true);
    window.addEventListener('resize', this.follow);
    this.mark();
  }

  mark() {
    [...this.list.children].forEach((item, i) => item.setAttribute('aria-selected', i === this.active));
    this.list.children[this.active]?.scrollIntoView({ block: 'nearest' });
  }

  hide() {
    window.removeEventListener('scroll', this.follow, true);
    window.removeEventListener('resize', this.follow);
    this.list.hidden = true;
    this.input.setAttribute('aria-expanded', 'false');
    // No choice: keep the field empty, so the placeholder shows.
    this.input.value = this.value ? this.options.find(([v]) => v === this.value)?.[1] ?? '' : '';
  }

  pick(value) {
    this.value = value;
    this.hide();
    this.onchange(value);
  }

  key(e) {
    if (e.key === 'Escape' && !this.list.hidden) { e.preventDefault(); this.hide(); return; }
    if (e.key === 'Enter') {
      e.preventDefault();
      if (!this.list.hidden && this.matches[this.active]) this.pick(this.matches[this.active][0]);
      return;
    }
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    if (this.list.hidden) { this.show(''); return; }
    this.active = Math.min(this.matches.length - 1, Math.max(0, this.active + step));
    this.mark();
  }
}

// One block of the settings: preferred language, further languages, checkboxes.
class LanguagePreference {
  // prefix: 'pref_audio' or 'pref_subs'
  constructor(prefix, extra = []) {
    this.prefix = prefix;
    const chosen = String(state.cfg[prefix] || '').split(',').filter((c) => c in LANGUAGES);
    this.codes = chosen.length ? chosen : [''];
    this.rows = el('div');
    const add = button('btn_add_language', () => { this.codes.push(''); this.draw(); });
    this.add = add;
    const check = (suffix) => {
      const key = `${prefix}_${suffix}`;
      const box = el('input', { type: 'checkbox', checked: !!state.cfg[key] });
      box.onchange = () => saveConfig({ [key]: box.checked });
      return el('label', { title: t(`tip_${key}`) }, box, el('span', { textContent: t(`chk_${suffix}`) }));
    };
    this.node = el('fieldset', {}, el('legend', { textContent: t(`lf_${prefix}`) }), this.rows,
      row(add), el('div', { className: 'checks' }, check('force'), check('original'), ...extra));
    this.draw();
  }

  draw() {
    this.rows.replaceChildren(...this.codes.map((code, i) => {
      const options = Object.keys(LANGUAGES).filter((c) => c === code || !this.codes.includes(c))
        .map((c) => [c, languageLabel(c)]);
      const select = new LanguageSelect([['', '—'], ...options], code, (value) => {
        this.codes[i] = value;
        this.save();
        this.draw();
      });
      const line = row(el('span', { textContent: `${i + 1}.` }), select.node);
      if (i) {
        const remove = button('btn_remove', () => { this.codes.splice(i, 1); this.save(); this.draw(); });
        line.append(remove);
      }
      return line;
    }));
    this.add.disabled = this.codes.includes('');
  }

  save() { saveConfig({ [this.prefix]: this.codes.filter(Boolean).join(',') }); }
}

// Radio buttons "embed" / ".srt file".
function subtitleMode(name, value, onchange) {
  const choice = (mode) => {
    const radio = el('input', { type: 'radio', name, value: mode, checked: value === mode });
    radio.onchange = () => onchange(mode);
    return el('label', {}, radio, el('span', { textContent: t(`radio_subs_${mode}`) }));
  };
  return row(choice('embed'), choice('srt'));
}

/* ---------- dialogs: one at a time ---------- */
class Dialog {
  static queue = [];

  // Queue this dialog; it is shown as soon as the ones before it are closed.
  open() {
    Dialog.queue.push(this);
    if (Dialog.queue.length === 1) this.show();
  }

  // Forget all dialogs (the backend that asked for them is gone).
  static reset() {
    Dialog.queue.length = 0;
    if ($('#dlg').open) $('#dlg').close();
  }

  // Subclasses provide the title, the body nodes, the buttons and what Escape does.
  title() { return t('title_error'); }
  content() { return []; }
  buttons() { return []; }
  escape() {}

  show() {
    const dlg = $('#dlg');
    this.finished = false;
    dlg.replaceChildren(el('h3', { textContent: this.title() }), ...this.content(),
      el('div', { className: 'row actions' }, ...this.buttons()));
    dlg.oncancel = (e) => { e.preventDefault(); this.close(() => this.escape()); };
    dlg.showModal();
  }

  // Close, run the follow-up action and show the next dialog.
  close(after) {
    if (this.finished) return;
    this.finished = true;
    $('#dlg').close();
    Dialog.queue.shift();
    if (after) after();
    if (Dialog.queue.length) Dialog.queue[0].show();
  }
}

// Message with OK button.
class Notice extends Dialog {
  constructor(titleKey, body, after) {
    super();
    Object.assign(this, { titleKey, body, after });
  }

  title() { return t(this.titleKey); }
  content() { return [el('p', { textContent: tr(this.body), dir: 'auto' })]; }
  buttons() { return [button('btn_ok', () => this.close(this.after), 'primary')]; }
  escape() { this.after?.(); }
}

// Yes/no question; Escape means no.
class Confirm extends Dialog {
  constructor(text, reply) {
    super();
    Object.assign(this, { text, reply });
  }

  content() { return [el('p', { textContent: this.text })]; }
  buttons() {
    return [button('btn_no', () => this.close(() => this.reply(false))),
      button('btn_yes', () => this.close(() => this.reply(true)), 'primary')];
  }
  escape() { this.reply(false); }
}

// A list to tick plus download settings. Subclasses fill in the texts and the answers.
class ChoiceDialog extends Dialog {
  okKey = 'btn_start_download';
  emptyKey = null;

  constructor(reply, rows, settings) {
    super();
    this.reply = reply;
    this.list = new CheckList(rows);
    this.settings = settings;
    this.error = el('p', { className: 'hint' });
  }

  header() { return ''; }
  answer() { return null; }       // reply for OK
  dismissed() { return null; }    // reply for Cancel and Escape

  content() {
    return [el('p', { textContent: this.header() }), ...this.list.nodes, this.settings.node, this.error];
  }

  buttons() {
    return [button('btn_dialog_cancel', () => this.close(() => this.escape())),
      button(this.okKey, () => this.accept(), 'primary')];
  }

  escape() { this.reply(this.dismissed()); }

  accept() {
    if (!this.list.chosen().length) { this.error.textContent = t(this.emptyKey); return; }
    this.close(() => this.reply(this.answer()));
  }
}

// Seconds as m:ss, '' if unknown.
function duration(value) {
  const secs = Math.round(value || 0);
  return secs ? `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, '0')}` : '';
}

// Audio and subtitle language of a playlist: from the template or one language each.
class LanguageBox {
  constructor(previous) {
    const choice = previous || { template: true };
    this.audio = choice.audio?.[0] || 'orig';
    this.sub = choice.subs?.[0] || '';
    const languages = Object.keys(LANGUAGES).map((c) => [c, languageLabel(c)]);
    const original = ['orig', t('lang_original')];
    this.template = el('input', { type: 'checkbox', checked: !!choice.template });
    const audio = new LanguageSelect([original, ...languages], this.audio, (v) => { this.audio = v; });
    const sub = new LanguageSelect([['', t('no_subs_wanted')], original, ...languages], this.sub,
      (v) => { this.sub = v; });
    const own = el('fieldset', { className: 'plain' },
      row(el('span', { textContent: t('lf_pref_audio') }), audio.node),
      row(el('span', { textContent: t('lf_pref_subs') }), sub.node));
    sub.input.placeholder = t('no_subs_wanted');
    this.template.onchange = () => { own.disabled = this.template.checked; };
    this.template.onchange();
    this.node = el('fieldset', {}, el('legend', { textContent: t('dlg_languages') }),
      el('label', { className: 'template' }, this.template, el('span', { textContent: t('chk_quick_use_prefs') })), own);
  }

  values() {
    if (this.template.checked) return { template: true };
    return { audio: [this.audio], subs: this.sub ? [this.sub] : [] };
  }
}

// Choosing playlist entries.
class PlaylistDialog extends ChoiceDialog {
  okKey = 'btn_remember_selection';
  emptyKey = 'msg_select_one_entry';

  constructor(m, reply) {
    const rows = m.entries.map((e, i) => {
      const icons = (e.done.includes('audio') ? ' 🎵' : '') + (e.done.includes('video') ? ' 🎬' : '');
      return {
        text: `${i + 1}.  ${e.title || t('entry_default_title', { i: i + 1 })}`
          + (e.unavailable ? t('entry_unavailable_suffix') : icons),
        side: duration(e.duration),
        unavailable: e.unavailable,
        cls: e.unavailable ? 'bad' : icons ? 'done' : '',
        checked: m.checked ? m.checked.includes(i) : !e.unavailable && !icons,
      };
    });
    super(reply, rows, new SettingsBox(m.mode, m.bitrate, true));
    this.message = m;
    this.languages = new LanguageBox(m.languages);
    this.list.tools.append(button('sel_only_downloadable', () => this.list.select((i) => !i.unavailable)));
  }

  title() {
    const name = this.message.title || t('pl_title_unknown');
    return t('dlg_playlist_title', { prefix: t('pl_title_prefix', { t: name }) });
  }

  header() {
    const { entries } = this.message;
    const done = entries.filter((e) => e.done.length && !e.unavailable).length;
    return t('pl_header_count', { n: entries.length }) + (done ? t('pl_header_done', { n: done }) : '');
  }

  content() {
    const nodes = super.content();
    nodes.splice(nodes.length - 1, 0, this.languages.node);   // above the error line
    return nodes;
  }

  answer() {
    const indices = this.list.chosen();
    return { ok: true, indices, checked: indices, ...this.settings.values(), languages: this.languages.values() };
  }

  dismissed() { return { ok: false, checked: this.list.chosen() }; }
}

// Quick download of several URLs.
class MultiUrlDialog extends ChoiceDialog {
  emptyKey = 'msg_select_one_url';

  constructor(m, reply) {
    super(reply, m.urls.map((u) => ({ text: u, checked: true })), new SettingsBox(m.mode, m.bitrate, false));
    this.urls = m.urls;
  }

  title() { return t('dlg_multi_title'); }
  header() { return t('multi_url_header', { n: this.urls.length }); }
  answer() { return { urls: this.list.chosen().map((i) => this.urls[i]), ...this.settings.values() }; }
}

// General settings, opened with the gear button. Every change is saved at once.
class SettingsDialog extends Dialog {
  title() { return t('dlg_settings_title'); }

  content() {
    const mode = subtitleMode('pref_subs_mode', state.cfg.pref_subs_mode === 'srt' ? 'srt' : 'embed',
      (value) => saveConfig({ pref_subs_mode: value }));
    return [el('div', { className: 'settings' },
      el('h4', { textContent: t('lf_preferred') }),
      el('p', { className: 'hint', textContent: t('hint_preferred') }),
      new LanguagePreference('pref_audio').node,
      new LanguagePreference('pref_subs', [mode]).node)];
  }

  buttons() {
    const close = button('btn_close', () => this.close(), 'primary');
    close.autofocus = true;            // not the first dropdown, which would open at once
    return [close];
  }
}
