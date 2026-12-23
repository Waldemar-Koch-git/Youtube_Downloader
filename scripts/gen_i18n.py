"""One-time import of the v5 translations plus the v6 texts into ui/i18n.js."""
import ast, json, sys

# WARNING: only produces en, de and fa. Running it overwrites ui/i18n.js,
# so the zh and ru tables in that file would be lost.
NEW = {
 # key: (en, de, fa)
 'btn_update': ('⬇ Update packages', '⬇ Pakete aktualisieren', '⬇ به‌روزرسانی بسته‌ها'),
 'btn_reset_packages': ('Reset to shipped packages', 'Auf Auslieferungsstand zurücksetzen', 'بازگشت به بسته‌های اولیه'),
 'btn_import_config': ('Import old settings file', 'Alte Einstellungsdatei importieren', 'وارد کردن تنظیمات قدیمی'),
 'btn_ok': ('OK', 'OK', 'تأیید'),
 'btn_yes': ('Continue', 'Fortfahren', 'ادامه'),
 'btn_no': ('Stop', 'Stoppen', 'توقف'),
 'btn_dialog_cancel': ('Cancel', 'Abbrechen', 'انصراف'),
 'btn_start_download': ('Download', 'Herunterladen', 'دانلود'),
 'theme_auto': ('Theme: system', 'Design: System', 'پوسته: سیستم'),
 'theme_light': ('Theme: light', 'Design: hell', 'پوسته: روشن'),
 'theme_dark': ('Theme: dark', 'Design: dunkel', 'پوسته: تیره'),
 'sec_log': ('Log', 'Protokoll', 'گزارش'),
 'status_updating': ('Updating packages...', 'Pakete werden aktualisiert...', 'در حال به‌روزرسانی بسته‌ها...'),
 'status_update_done': ('Update installed.', 'Update installiert.', 'به‌روزرسانی نصب شد.'),
 'status_up_to_date': ('All packages are up to date.', 'Alle Pakete sind aktuell.', 'همه بسته‌ها به‌روز هستند.'),
 'msg_update_done': ('The update is installed. The backend restarts now.',
                     'Das Update ist installiert. Das Backend startet jetzt neu.',
                     'به‌روزرسانی نصب شد. بخش پردازش دوباره راه‌اندازی می‌شود.'),
 'msg_reset_done': ('The shipped packages are active again. The backend restarts now.',
                    'Die mitgelieferten Pakete sind wieder aktiv. Das Backend startet jetzt neu.',
                    'بسته‌های اولیه دوباره فعال شدند. بخش پردازش دوباره راه‌اندازی می‌شود.'),
 'msg_backend_stopped': ('The backend stopped. {e}', 'Das Backend wurde beendet. {e}', 'بخش پردازش متوقف شد. {e}'),
 'btn_force_stop': ('✕ Force stop', '✕ Sofort beenden', '✕ توقف اجباری'),
}

# Read the _EN/_DE/_FA dicts from the v5 source (without executing it).
src = sys.argv[1]
tables = {}
for node in ast.parse(open(src, encoding='utf-8').read()).body:
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        target = node.targets[0] if isinstance(node, ast.Assign) else node.target
        if getattr(target, 'id', '') in ('_EN', '_DE', '_FA'):
            tables[target.id[1:].lower()] = ast.literal_eval(node.value)
for i, lang in enumerate(('en', 'de', 'fa')):
    tables[lang].update({k: v[i] for k, v in NEW.items()})
with open('ui/i18n.js', 'w', encoding='utf-8') as fh:
    fh.write("'use strict';\nconst I18N = " + json.dumps(tables, ensure_ascii=False, indent=1) + ';\n')
print({k: len(v) for k, v in tables.items()})
