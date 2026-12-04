// Progressive enhancement only (frontend §1, §5.2). Every number is already in the HTML; this
// file localises times, escalates staleness, and offers a reload when newer data is deployed.
(function () {
  'use strict';
  var body = document.body;
  var now = Date.now();
  var rtf = window.Intl && Intl.RelativeTimeFormat ? new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' }) : null;

  function minutesSince(iso) { return Math.round((now - new Date(iso).getTime()) / 60000); }
  function ago(mins) {
    if (!rtf) return null;
    if (mins < 1) return 'just now';
    if (mins < 60) return rtf.format(-mins, 'minute');
    if (mins < 1440) return rtf.format(-Math.round(mins / 60), 'hour');
    return rtf.format(-Math.round(mins / 1440), 'day');
  }
  function abs(d, opts) { return d.toLocaleString(undefined, opts); }
  var full = { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' };

  document.querySelectorAll('time.js-ago').forEach(function (el) {
    var iso = el.getAttribute('datetime');
    var text = ago(minutesSince(iso));
    var a = abs(new Date(iso), full);
    el.title = a;
    if (text) { el.textContent = text; el.setAttribute('aria-label', a); }
  });

  document.querySelectorAll('time.js-local').forEach(function (el) {
    var d = new Date(el.getAttribute('datetime'));
    el.textContent = abs(d, full);
    if (d.getTime() < now) {
      var s = document.createElement('span');
      s.className = 'kicked';
      s.textContent = ' · started; waiting for the final score';
      el.after(s);
    }
  });
  document.querySelectorAll('time.js-local-date').forEach(function (el) {
    el.textContent = abs(new Date(el.getAttribute('datetime')), { month: 'short', day: 'numeric' });
  });

  // Staleness: one missed hourly run is tolerated (90 min), six hours is a hard warning.
  var ref = document.getElementById('refreshed');
  var phase = body.dataset.phase;
  if (ref && (phase === 'regular' || phase === 'preseason')) {
    var mins = minutesSince(ref.dataset.refreshedUtc);
    var box = document.getElementById('stale');
    if (mins >= 360) {
      box.hidden = false; box.className = 'stale stale--hard';
      box.textContent = 'This data is ' + Math.round(mins / 60) + ' hours old. The hourly update has not run. Treat every number here as out of date.';
      body.dataset.age = 'hard';
    } else if (mins >= 90) {
      box.hidden = false; box.className = 'stale stale--soft';
      box.textContent = 'This data is ' + mins + ' minutes old; it normally refreshes every hour.';
      body.dataset.age = 'soft';
    }
  }

  // Newer data deployed since this page loaded: say so, never re-render underneath the reader.
  var mine = body.dataset.dataVersion;
  function check() {
    if (document.hidden || !window.fetch) return;
    fetch('data/version.json', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (v) { if (v && v.data_version && v.data_version !== mine) document.getElementById('newer').hidden = false; })
      .catch(function () {});
  }
  setInterval(check, 5 * 60 * 1000);
  document.addEventListener('visibilitychange', check);
})();
