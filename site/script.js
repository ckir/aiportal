/**
 * Copyright (c) 2026 Costas Kirgoussios
 *
 * This software is licensed under the PolyForm Noncommercial License 1.0.0.
 * You may obtain a copy of the License at:
 * https://polyformproject.org/licenses/noncommercial/1.0.0/
 */

// Copy buttons only. The page works without JS: every command is plain text.
var statusTimers = [];
document.querySelectorAll('#quickstart button[data-copy]').forEach(function (btn) {
  var label = btn.textContent;
  var status = document.getElementById('copy-status');
  var timer = null;

  btn.addEventListener('click', function () {
    var text = btn.getAttribute('data-copy');
    if (!text) return;

    function done(ok) {
      clearTimeout(timer);
      statusTimers.forEach(clearTimeout);
      statusTimers = [];
      btn.textContent = ok ? 'Copied' : 'Failed';
      if (status) {
        status.textContent = ok ? 'Copied to clipboard: ' + text : 'Could not copy automatically. Select and copy the command.';
      }
      timer = setTimeout(function () {
        btn.textContent = label;
      }, 2000);
      statusTimers.push(setTimeout(function () {
        if (status) status.textContent = '';
      }, 3000));
    }

    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        done(true);
      }, function () {
        done(false);
      });
    } else {
      try {
        var area = document.createElement('textarea');
        area.value = text;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        var ok = document.execCommand('copy');
        document.body.removeChild(area);
        done(ok);
      } catch (e) {
        done(false);
      }
    }
  });
});
