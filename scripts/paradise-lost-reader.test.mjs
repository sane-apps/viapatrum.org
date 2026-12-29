import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import assert from 'node:assert/strict';
import { JSDOM } from 'jsdom';

const dist = process.env.FATHERS_DIST || fileURLToPath(new URL('../dist/', import.meta.url));
const script = readFileSync(new URL('../assets/paradise-lost.js', import.meta.url), 'utf8');

async function reader(t, book = 1) {
  const html = readFileSync(resolve(dist, 'paradise-lost', 'book-' + book, 'index.html'), 'utf8');
  const { window } = new JSDOM(html, { runScripts: 'outside-only', url: 'https://local.test/' });
  t.after(() => window.close());
  const { document } = window;
  const audio = document.querySelector('audio');
  const scrolls = [];
  window.HTMLElement.prototype.scrollIntoView = function () { scrolls.push(this.id); };
  window.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  window.HTMLImageElement.prototype.decode = async () => {};
  window.HTMLElement.prototype.getBoundingClientRect = () => ({ top: 900 });
  window.matchMedia = () => ({ matches: true });
  window.scrollBy = () => scrolls.push(document.querySelector(".pl-now")?.closest("li, p").id);
  window.fetch = async path => ({ ok: true, json: () => JSON.parse(readFileSync(path.startsWith('/assets/') ? new URL('..' + path, import.meta.url) : resolve(dist, '.' + path))) });
  window.eval(script);
  await new Promise(setImmediate);
  Object.defineProperty(audio, 'paused', { value: false });
  function play(line, event = 'timeupdate') {
    const path = document.querySelector('[data-pl-audio]').dataset.timings;
    const segment = JSON.parse(readFileSync(path.startsWith('/assets/') ? new URL('..' + path, import.meta.url) : resolve(dist, '.' + path))).find(s => s.line_start === line);
    audio.currentTime = segment.start + .25;
    audio.dispatchEvent(new window.Event(event));
  }
  return { window, document, audio, scrolls, play };
}

test('Book I follows narration until manual scrolling, then resumes on Follow or seek', async t => {
  const { window, document, audio, scrolls, play } = await reader(t);
  const { starts } = JSON.parse(readFileSync(new URL('../assets/book-1.50a2eeeed7.json', import.meta.url)));
  assert.ok(starts.every((time, i) => i === 0 || time - starts[i - 1] >= 5), 'a word is lit too briefly to see');
  assert.equal(document.querySelector('.pl-dock audio'), audio);
  for (const title of document.querySelectorAll('.pl-passage')) {
    assert.ok(title.nextElementSibling.matches('.pl-lnum'));
  }
  assert.equal(document.querySelector('#plate-4').closest('li').id, 'l201');
  assert.equal(document.querySelectorAll('.pl-book-head + .pl-spoken p').length, 8);
  assert.equal(document.querySelectorAll('.pl-reading-sec + .pl-spoken p').length, 4);
  audio.currentTime = 2470;
  audio.dispatchEvent(new window.Event('timeupdate'));
  assert.equal(document.querySelector('.pl-reading-sec + .pl-spoken .pl-now').textContent, 'reading');
  audio.currentTime = 65;
  audio.dispatchEvent(new window.Event('timeupdate'));
  assert.equal(document.querySelector('.pl-now'), null);
  for (const [time, word] of [[0.2, undefined], [23.4, 'men.'], [23.7, 'Book'], [66.15, undefined], [66.35, 'Of']]) {
    audio.currentTime = time;
    audio.dispatchEvent(new window.Event('timeupdate'));
    assert.equal(document.querySelector('.pl-now')?.textContent, word, `at ${time}s`);
  }
  audio.currentTime = 1.6;
  audio.dispatchEvent(new window.Event('timeupdate'));
  assert.equal(document.querySelector('.pl-now').textContent, 'wakes');
  assert.equal(document.querySelector('.pl-dock .pl-next').textContent, 'Next · Invocation');
  assert.equal(document.querySelector('#pl-popover').parentElement, document.body);
  scrolls.length = 0;
  play(1);
  assert.equal(document.querySelectorAll('.is-speaking').length, 1);
  assert.equal(document.querySelector('.pl-now').closest('li').id, 'l1');
  assert.deepEqual(scrolls, ['l1']);
  window.dispatchEvent(new window.Event('wheel'));
  play(17);
  assert.ok(document.querySelector('#l17.is-speaking'));
  assert.deepEqual(scrolls, ['l1']);
  document.querySelector('.pl-dock button').click();
  assert.equal(scrolls.at(-1), 'l17');
  window.dispatchEvent(new window.Event('touchmove'));
  play(1, 'seeked');
  assert.equal(scrolls.at(-1), 'l1');
  document.querySelector('.pl-dock button:last-child').click();
  play(17);
  assert.equal(scrolls.at(-1), 'l1');
});

test('Book II retains the printed layout and audio highlighting', async t => {
  const { document, play } = await reader(t, 2);
  assert.equal(document.querySelector('.pl-dock'), null);
  play(1);
  assert.ok(document.querySelector('#l1.is-speaking'));
});
