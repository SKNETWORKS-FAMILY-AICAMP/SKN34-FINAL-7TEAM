import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const src = resolve(process.env.CAIFE_PROJECT_ROOT, 'frontend/src/features/order');
const {makeOrderTurn, prepareOrderDecision, EMPTY_OPTIONS, EMPTY_CHECKOUT} =
  await import(pathToFileURL(resolve(src, 'orderAssistant.js')));
const {addCartItem} = await import(pathToFileURL(resolve(src, 'voiceOrder.js')));
const {items, initial, text, decision, context = {}} = JSON.parse(readFileSync(0, 'utf8'));
const state = context.prior ?? {
  screen: 'menu', menuView: {category: '전체'}, dining: '매장 이용',
  cart: [], selectedItem: null, optionDraft: EMPTY_OPTIONS, checkoutState: EMPTY_CHECKOUT,
  checkout: false, pending: context.pending ?? null, voiceDraft: null, confirmHome: false, afterVoiceAdd: false, largeText: false
};
for (const row of (context.prior ? [] : initial)) {
  const item = items.find(item => item.id === row.id);
  state.cart = addCartItem(state.cart, item, row.quantity);
}
const makeTurn = state => makeOrderTurn({transcript: text, items, history: context.history ?? [], state});
const snapshot = state => {
  const {phase, category, dining, cart, pending, large_text} = makeTurn(state).state;
  return {phase, category, dining, cart: cart.map(({menu_id, quantity, option_ids}) =>
    ({id: menu_id, quantity, options: option_ids})), pending: pending?.field ?? null,
    ...(large_text ? {large_text} : {})};
};
if (!decision) {
  console.log(JSON.stringify({turn: makeTurn(state), before: snapshot(state)}));
} else {
  const {next, message} = prepareOrderDecision({decision, state, items});
  console.log(JSON.stringify({after: snapshot(next), message, ...(context.history ? {next} : {})}));
}
