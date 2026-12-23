'use strict';
// Runs in <head>, so an explicit light/dark choice applies before the first paint.
// The config file stays authoritative; localStorage only caches it, because the
// backend delivers the config after the page is already visible.
// theme: 'light', 'dark' or 'auto'.
function setTheme(theme) {
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;   // auto: follow the system
  try { localStorage.setItem('theme', theme); } catch { /* storage unavailable */ }
}
try { setTheme(localStorage.getItem('theme') || 'auto'); } catch { /* storage unavailable */ }
