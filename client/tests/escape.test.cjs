// Run with: node --test ../client/tests/   (or make -C server client-test)
const test = require('node:test');
const assert = require('node:assert/strict');
const { esc } = require('../escape.js');

test('escapes the five HTML-significant characters', () => {
  assert.equal(esc(`&<>"'`), '&amp;&lt;&gt;&quot;&#39;');
});

test('neutralises a script injection in trip copy', () => {
  const out = esc('<img src=x onerror="alert(1)">');
  assert.equal(out, '&lt;img src=x onerror=&quot;alert(1)&quot;&gt;');
  assert.ok(!out.includes('<'));
});

test('leaves plain text, unicode and numbers readable', () => {
  assert.equal(esc('Sabah → Dolomites · 12 days'), 'Sabah → Dolomites · 12 days');
  assert.equal(esc(2800), '2800');
});

test('null and undefined become empty strings, not "null"', () => {
  assert.equal(esc(null), '');
  assert.equal(esc(undefined), '');
});
