'use strict';
// Modal dialogs, one class per kind. Uses t() and tr() from main.js.
//
//   Dialog                  queue, title, buttons, Escape key
//     Notice                message with OK
//     Confirm               yes / no question
//     ChoiceDialog          checkbox list + mode/bitrate settings
//       PlaylistDialog      entries of a playlist
//       MultiUrlDialog      several URLs of a quick download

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

  answer() {
    const indices = this.list.chosen();
    return { ok: true, indices, checked: indices, ...this.settings.values() };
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
