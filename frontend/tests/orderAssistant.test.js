import assert from 'node:assert/strict';
import test from 'node:test';
import { EMPTY_CHECKOUT, EMPTY_OPTIONS, makeOrderTurn, prepareOrderDecision } from '../src/features/order/orderAssistant.js';

const items = [
  { id: 'hot', name: '아메리카노', categories: ['커피'], group: '음료', temperature: 'HOT', price: 1700, option_groups: [] },
  { id: 'ice', name: '아메리카노', categories: ['커피'], group: '음료', temperature: 'ICE', price: 2000,
    option_groups: [{ id: 'shot', label: '샷', choices: [{ id: 'shot-1', label: '샷 한 개', price: 600 }, { id: 'shot-2', label: '샷 두 개', price: 1200 }] }] },
];
const initial = {
  screen: 'home', menuView: { category: '전체' }, selectedItem: null,
  optionDraft: EMPTY_OPTIONS, cart: [], dining: null, checkout: false, checkoutState: EMPTY_CHECKOUT,
  confirmHome: false, pending: null, voiceDraft: null, afterVoiceAdd: false,
};
const apply = (state, actions) => prepareOrderDecision({ state, items, decision: { actions } });

test('a follow-up preserves the first cup, quantity and takeaway before opening review', () => {
  const first = apply(initial, [
    { type: 'set_dining', value: '포장' },
    { type: 'ask', field: 'temperature', text: '나머지 한 잔은 어떤 온도로 드릴까요?',
      choices: ['아이스', '따뜻하게'], items: [{ menu_ids: ['ice'], quantity: 1 }, { menu_ids: ['ice', 'hot'], quantity: 1 }] },
  ]);
  assert.equal(first.next.cart.length, 0);
  const secondTurn = makeOrderTurn({ transcript: '따뜻하게요', items, history: [], state: first.next });
  assert.equal(secondTurn.state.dining, '포장');
  assert.deepEqual(secondTurn.state.pending.items, [
    { menu_ids: ['ice'], quantity: 1 }, { menu_ids: ['ice', 'hot'], quantity: 1 },
  ]);
  assert.equal(secondTurn.catalog.length, 2);
  const review = apply(first.next, [
    { type: 'add_items', items: [{ menu_id: 'ice', quantity: 1 }, { menu_id: 'hot', quantity: 1 }] },
    { type: 'open_checkout' },
  ]).next;
  assert.deepEqual(review.cart.map((entry) => [entry.id, entry.quantity]), [['ice', 1], ['hot', 1]]);
  assert.equal(review.checkout, true);
  assert.equal(review.dining, '포장');
  assert.equal(review.checkoutState.step, 'review');
  assert.equal(review.pending, null);
});

test('only enabled buttons can be used, and previous returns to the preceding checkout step', () => {
  const order = apply(initial, [
    { type:'set_dining', value:'포장' },
    { type:'add_items', items:[{ menu_id:'ice', quantity:1, option_ids:[] }] },
    { type:'open_checkout' },
  ]).next;
  const { next: supplies } = apply(order, [{ type:'press_control', control_id:'continue_checkout' }]);
  const { next: payment } = apply(supplies, [{ type:'press_control', control_id:'skip_supplies' }]);
  const turn = makeOrderTurn({ transcript:'이전 버튼 눌러 주세요', items, history:[], state:payment });
  assert.equal(turn.state.controls.find(control => control.id === 'checkout_back').label, '이전');
  assert.ok(!turn.state.controls.some(control => control.id === 'continue_checkout'));
  assert.throws(() => apply(payment,[{ type:'press_control', control_id:'continue_checkout' }]), /유효하지 않은/);
  assert.throws(() => apply(payment,[{ type:'press_control', control_id:'reset_order' }]), /유효하지 않은/);
  const { next } = apply(payment, [{ type:'press_control', control_id:'checkout_back' }]);
  assert.equal(next.checkoutState.step, 'supplies');
  assert.deepEqual(next.cart, payment.cart);
  assert.equal(next.dining, payment.dining);
});

test('voice uses the visible text size control and preserves the order', () => {
  const order = apply(initial, [{ type: 'add_items', items: [{ menu_id: 'ice', quantity: 1, option_ids: [] }] }]).next;
  const turn = makeOrderTurn({ transcript: '글씨 크게 볼 수 있어요?', items, history: [], state: order });
  assert.equal(turn.state.large_text, false);
  assert.equal(turn.state.controls.find(control => control.id === 'large_text').label, '크게 보기');
  const enlarged = apply(order, [{ type: 'press_control', control_id: 'large_text' }]);
  assert.equal(enlarged.next.largeText, true);
  assert.match(enlarged.message, /글씨를 크게/);
  assert.equal(enlarged.next.screen, order.screen);
  assert.equal(enlarged.next.cart, order.cart);
  const turnAfter = makeOrderTurn({ transcript: '기본 글씨 크기로 해 주세요', items, history: [], state: enlarged.next });
  assert.equal(turnAfter.state.large_text, true);
  assert.equal(turnAfter.state.controls.find(control => control.id === 'default_text').label, '기본 크기');
  assert.equal(apply(enlarged.next, [{ type: 'press_control', control_id: 'default_text' }]).next.largeText, false);
});

test('the visible clear button empties mixed orders without leaving the menu', () => {
  const state = apply(initial, [
    { type: 'set_dining', value:'포장' },
    { type: 'add_items', items: [
      { menu_id:'ice', quantity:1, option_ids:[] },
      { menu_id:'hot', quantity:2, option_ids:[] },
    ] },
  ]).next;
  const { next, message } = apply(state, [{ type:'press_control', control_id:'clear_cart' }]);
  assert.deepEqual(next.cart, []);
  assert.equal(next.dining, '포장');
  assert.equal(next.screen, 'menu');
  assert.equal(next.confirmHome, false);
  assert.match(message, /모두 지웠어요/);
  assert.throws(() => apply(next, [{ type:'press_control', control_id:'clear_cart' }]));
});

test('opening the start screen asks before removing an existing order', () => {
  const order = apply(initial,[{ type:'add_items', items:[{ menu_id:'ice', quantity:1, option_ids:[] }] }]).next;
  const { next: confirmation } = apply(order,[{ type:'press_control', control_id:'start_home' }]);
  assert.ok(confirmation.confirmHome);
  assert.deepEqual(confirmation.cart,order.cart);
  const { next } = apply(confirmation,[{ type:'press_control', control_id:'keep_order' }]);
  assert.equal(next.confirmHome,false);
  assert.deepEqual(next.cart,order.cart);
});

test('invalid cart changes leave the original order intact', () => {
  assert.throws(() => apply(initial, [
    { type: 'set_dining', value: '포장' },
    { type: 'add_items', items: [{ menu_id: 'ice', quantity: 1 }, { menu_id: 'missing', quantity: 1 }] },
  ]), /유효하지 않은/);
  assert.deepEqual(initial.cart, []);
  assert.equal(initial.dining, null);
});

test('the same drink with different options becomes two cart lines before checkout', () => {
  const order = apply(initial, [
    { type: 'set_dining', value: '포장' },
    { type: 'add_items', items: [
      { menu_id: 'ice', quantity: 1, option_ids: [] },
      { menu_id: 'ice', quantity: 1, option_ids: ['shot-1'] },
    ] },
  ]).next;
  assert.deepEqual(order.cart.map(({ quantity, price, selectedOptions }) =>
    [quantity, price, selectedOptions.map(({ choice_id }) => choice_id)]), [[1, 2000, []], [1, 2600, ['shot-1']]]);
  assert.notEqual(order.cart[0].lineId, order.cart[1].lineId);
  assert.equal(order.checkout, false);
  const checkout = apply(order, [{ type: 'open_checkout' }]).next;
  assert.equal(checkout.checkout, true);
  assert.equal(checkout.checkoutState.step, 'review');
  assert.equal(checkout.dining, '포장');
  assert.deepEqual(checkout.cart, order.cart);
});

test('options and checkout transitions check the catalog and current stage', () => {
  assert.throws(() => apply(initial, [
    { type: 'open_options', menu_id: 'ice' },
    { type: 'set_options', option_ids: ['shot-1', 'shot-2'] },
  ]), /유효하지 않은/);
  const draft = apply(initial, [
    { type: 'open_options', menu_id: 'ice' },
    { type: 'set_options', quantity: 2, option_ids: ['shot-1'] },
  ]).next;
  assert.deepEqual(draft.optionDraft, { quantity: 2, choices: { shot: 'shot-1' } });
  assert.throws(() => apply(initial, [{ type: 'advance_checkout' }]), /유효하지 않은/);
  assert.throws(() => apply(initial, [{ type: 'charge_payment' }]), /유효하지 않은/);
});

test('a reply in the customer language replaces Korean receipts', () => {
  const { next, message } = prepareOrderDecision({ state: initial, items, decision: {
    actions: [{ type: 'add_items', items: [{ menu_id: 'ice', quantity: 1 }] }],
    customer_reply: 'I added one iced Americano. Anything else?',
  } });
  assert.equal(next.cart.length, 1);
  assert.equal(message, 'I added one iced Americano. Anything else?');
});

test('receipts follow successful actions and a second action cannot hide what was added', () => {
  const { next, message } = prepareOrderDecision({ state: initial, items, decision: {
    actions: [{ type: 'add_items', items: [{ menu_id: 'ice', quantity: 2 }] }],
    customer_reply: '더 주문하실 게 있으세요?',
  } });
  assert.match(message, /2잔 담았어요.*더 주문하실/);
  const edit = apply(next, [{ type: 'set_cart_quantity', line_id: next.cart[0].lineId, quantity: 1 }]);
  assert.equal(edit.next.cart[0].quantity, 1);
  const remove = apply(edit.next, [{ type: 'set_cart_quantity', line_id: next.cart[0].lineId, quantity: 0 }]);
  assert.equal(remove.next.cart.length, 0);
  assert.equal(next.cart[0].quantity, 2);
  assert.throws(() => apply(next, [{ type: 'set_cart_quantity', line_id: 'stale', quantity: 0 }]));
  const confirmed = apply(initial, [
    { type: 'add_items', items: [{ menu_id: 'ice', quantity: 2 }] }, { type: 'open_checkout' },
  ]);
  assert.match(confirmed.message, /2잔 담았어요.*주문 내역/);
});
