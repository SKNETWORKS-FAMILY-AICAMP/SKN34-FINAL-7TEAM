import assert from 'node:assert/strict';
import test from 'node:test';
import { observeApproach } from '../src/features/voice/approachCamera.js';

test('a visitor present from the first frame can leave and start a new session', async (t) => {
  let sample;
  let personPresent = true;
  const track = { addEventListener() {}, stop: t.mock.fn() };
  const video = { play: async () => {}, readyState: 2, currentTime: 0 };
  const document = { hidden: false, createElement: () => video };
  Object.defineProperty(globalThis, 'document', { configurable: true, value: document });
  t.after(() => { delete globalThis.document; });
  t.mock.getter(globalThis, 'navigator', () => ({
    mediaDevices: { getUserMedia: async () => ({ getVideoTracks: () => [track], getTracks: () => [track] }) },
  }));
  let signalReady;
  const ready = new Promise((resolve) => { signalReady = resolve; });
  t.mock.method(globalThis, 'setInterval', (tick) => { sample = tick; signalReady(); return 0; });
  t.mock.method(globalThis, 'clearInterval', () => {});

  const events = [];
  const detector = { hasPerson: () => personPresent, close: t.mock.fn() };
  const stop = observeApproach({
    onApproach: () => events.push('arrive'),
    onDeparture: () => events.push('depart'),
    onUnavailable: () => events.push('unavailable'),
  }, async () => detector);
  try {
    await ready;
    const frames = (present, count) => {
      personPresent = present;
      for (let i = 0; i < count; i++) {
        video.currentTime += 0.25;
        sample();
      }
    };
    frames(true, 2);
    frames(false, 9);
    for (let i = 0; i < 10; i++) sample();
    assert.deepEqual(events, ['arrive']);
    frames(true, 3);
    frames(false, 9);
    document.hidden = true;
    frames(false, 20);
    document.hidden = false;
    frames(false, 1);
    assert.deepEqual(events, ['arrive']);
    frames(false, 9);
    frames(true, 2);
    assert.deepEqual(events, ['arrive', 'depart', 'arrive']);
  } finally {
    stop();
  }
  assert.equal(track.stop.mock.callCount(), 1);
  assert.equal(detector.close.mock.callCount(), 1);
});
