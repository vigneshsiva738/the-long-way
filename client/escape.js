/*
 * escape.js — the one place that makes data safe for innerHTML.
 *
 * Anything that comes from the API (trip copy, departure labels, promo labels,
 * booking references, error messages) or from the visitor must pass through
 * esc() before it is placed into a template string that is assigned to
 * innerHTML. Load this file before script.js and booking.js.
 */
(function (root) {
  const ENTITY = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

  function esc(value) {
    if (value === null || value === undefined) return '';
    return String(value).replace(/[&<>"']/g, (ch) => ENTITY[ch]);
  }

  root.esc = esc;
  if (typeof module !== 'undefined' && module.exports) module.exports = { esc };
})(typeof window !== 'undefined' ? window : globalThis);
