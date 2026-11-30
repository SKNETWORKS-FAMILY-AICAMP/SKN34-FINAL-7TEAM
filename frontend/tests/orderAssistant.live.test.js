import assert from 'node:assert/strict';
import test from 'node:test';
import { EMPTY_CHECKOUT, EMPTY_OPTIONS, makeOrderTurn, prepareOrderDecision } from '../src/features/order/orderAssistant.js';

const base = process.env.CAIFE_LIVE_TEST_URL;

async function kiosk() {
  const request = async (path, body) => {
    const response = await fetch(new URL(path, base), {
      signal: AbortSignal.timeout(15000),
      ...(body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
    });
    assert.equal(response.status, 200);
    return response.json();
  };
  const { items } = await request('/api/menus');
  const initial = {
    screen: 'home', menuView: { category: '전체' }, selectedItem: null, optionDraft: EMPTY_OPTIONS,
    cart: [], dining: null, checkout: false, checkoutState: EMPTY_CHECKOUT,
    confirmHome: false, pending: null, voiceDraft: null, afterVoiceAdd: false,
  };
  const getPlan = async (transcript, state, history = []) => {
    const result = await request('/api/assistant/turn', makeOrderTurn({ transcript, items, state, history }));
    assert.equal(result.source, 'openai');
    return prepareOrderDecision({ decision: result, state, items });
  };
  return { getPlan, initial };
}

test('live GPT splits drink options and opens checkout without submitting an order', { skip: !base }, async () => {
  const { getPlan, initial } = await kiosk();
  const transcript = '아아 두 잔 주세요. 한 잔만 샷 추가하고 포장할게요.';
  const { next: order, message } = await getPlan(transcript, initial);
  assert.equal(order.dining, '포장');
  assert.equal(order.checkout, false);
  assert.equal(order.cart.length, 2);
  assert.ok(order.cart.every(({ name, temperature, quantity }) => name === '아메리카노' && temperature === 'ICE' && quantity === 1));
  assert.deepEqual(order.cart.map(({ selectedOptions }) => selectedOptions.map(({ choice_id }) => choice_id).join()).sort(), ['', 'shot_1']);
  const { next: review } = await getPlan('없어요', order, [{ role: 'customer', text: transcript }, { role: 'assistant', text: message }]);
  assert.equal(review.checkout, true);
  assert.equal(review.checkoutState.step, 'review');
  assert.deepEqual(review.cart, order.cart);
});

test('live GPT keeps the latte order across a restroom question', { skip: !base }, async () => {
  const { getPlan, initial } = await kiosk();
  let state = initial;
  const history = [];
  async function turn(transcript) {
    const { next, message } = await getPlan(transcript, state, history);
    history.push({ role: 'customer', text: transcript }, { role: 'assistant', text: message });
    state = next;
    return message;
  }
  await turn('카페라테 한 잔 주세요.');
  assert.equal(state.pending?.field, 'temperature');
  assert.equal(state.cart.length, 0);
  const order = state.pending;
  const reply = await turn('잠깐, 화장실 어디예요?');
  assert.match(reply, /정문|오른쪽|2층/);
  assert.deepEqual(state.pending, order);
  assert.equal(state.cart.length, 0);
  const receipt = await turn('아까 그거 아이스로요.');
  assert.deepEqual(state.cart.map(x => [x.name, x.temperature, x.quantity]), [['카페라떼', 'ICE', 1]]);
  assert.equal(state.pending, null);
  assert.match(receipt, /담았어요/);
});

test('live GPT browses familiar coffee and answers without adding items', { skip: !base }, async () => {
  const { getPlan, initial } = await kiosk();
  const coffee = await getPlan('처음 왔는데 커피는 뭐가 있어요?', initial);
  assert.equal(coffee.next.menuView.category, '커피');
  assert.match(coffee.message, /아메리카노/);
  assert.match(coffee.message, /카페라[테떼]/);
  for (const [question, expected] of [
    ['포크 하나 주세요.', /카운터|직원/],
    ['파이썬 코딩 좀 알려 줘요.', /카페.*직원/],
    ['뜨거운 물 한 잔 주세요.', /카운터|직원/],
  ]) {
    const response = await getPlan(question, coffee.next);
    assert.match(response.message, expected);
    assert.deepEqual(response.next.cart, []);
    assert.deepEqual(response.next.menuView, coffee.next.menuView);
  }
});
