import assert from 'node:assert/strict';
import test from 'node:test';
import { observeApproach } from '../src/features/voice/approachCamera.js';

test('camera stays armed and reports a fresh arrival after the previous visitor leaves', async (t) => {
  let sample;
  let occupiedFrame = false;
  const pixels = new Uint8ClampedArray(48 * 36 * 4);
  const track = { addEventListener() {}, stop: t.mock.fn() };
  const context = {
    drawImage() {},
    getImageData() {
      for (let i = 0; i < pixels.length; i += 4) {
        const brightness = occupiedFrame ? (i < pixels.length / 2 ? 20 : 180) : 100;
        pixels.fill(brightness, i, i + 3);
      }
      return { data: pixels };
    },
  };
  const video = { play: async () => {}, readyState: 2, videoWidth: 320, videoHeight: 240 };
  Object.defineProperty(globalThis, 'document', { configurable: true, value: {
    hidden: false,
    createElement: (tag) => tag === 'video' ? video : { getContext: () => context },
  } });
  t.after(() => { delete globalThis.document; });
  t.mock.getter(globalThis, 'navigator', () => ({
    mediaDevices: { getUserMedia: async () => ({ getVideoTracks: () => [track], getTracks: () => [track] }) },
  }));
  let signalReady;
  const ready = new Promise((resolve) => { signalReady = resolve; });
  t.mock.method(globalThis, 'setInterval', (tick) => { sample = tick; signalReady(); return 0; });
  t.mock.method(globalThis, 'clearInterval', () => {});

  const events = [];
  const stop = observeApproach({
    onApproach: () => events.push('arrive'),
    onDeparture: () => events.push('depart'),
    onUnavailable: () => events.push('unavailable'),
  });
  try {
    await ready;
    const frames = (present, count) => {
      occupiedFrame = present;
      for (let i = 0; i < count; i++) sample();
    };
    frames(false, 6);
    frames(true, 5);
    frames(false, 8);
    frames(true, 5);
    assert.deepEqual(events, ['arrive']);
    frames(false, 14);
    frames(true, 5);
    assert.deepEqual(events, ['arrive', 'depart', 'arrive']);
  } finally {
    stop();
  }
  assert.equal(track.stop.mock.callCount(), 1);
});
