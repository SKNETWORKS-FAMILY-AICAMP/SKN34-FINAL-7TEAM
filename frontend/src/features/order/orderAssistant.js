import { addCartItem, cartLineId } from './voiceOrder.js';
import { PAYMENT_OPTIONS, paymentLabel } from '../checkout/payment.js';

export const EMPTY_OPTIONS = { quantity: 1, choices: {} };
export const EMPTY_CHECKOUT = { step: 'review', supplies: [], payment: null };
export const CHECKOUT_STEPS = ['review', 'supplies', 'payment', 'confirm'];
export const CART_QUANTITY_BUTTONS = {
  decrease: '−',
  increase: '＋',
  maximum: 99,
  screens: {
    menu: { location: '메뉴판 아래 주문 목록', minimum: 0 },
    review: { location: '주문 확인창', minimum: 1 },
  },
};
export const SUPPLIES = [['straw', '빨대 / 스틱'], ['bag', '캐리어 / 봉투'], ['self', '직접 가져갈게요']];

const DINING = ['매장 이용', '포장'];
const PENDING_FIELDS = ['menu', 'temperature', 'quantity', 'option', 'dining', 'supplies', 'payment', 'cart_line'];

function assertOrder(condition) {
  if (!condition) throw new Error('유효하지 않은 주문 안내입니다.');
}

function boundedText(value, maxLength) {
  assertOrder(typeof value === 'string' && value.trim() && value.length <= maxLength);
  return value.trim();
}

const validQuantity = (value) => Number.isInteger(value) && value >= 1 && value <= 9;
const compact = (value) => value.normalize('NFC').replace(/\s/g, '');

export function canAdvanceCheckout({ step, payment, cart, dining }) {
  return cart.length > 0 && (step === 'review' && Boolean(dining)
    || step === 'supplies'
    || step === 'payment' && Boolean(paymentLabel(payment)) && cart.every((item) => Number.isFinite(item.price)));
}

export function checkoutGuide(step, dining) {
  return {
    review: dining ? '주문 내역과 금액을 확인해 주세요.' : '주문 내역을 확인하고 매장이나 포장을 골라 주세요.',
    supplies: '필요한 일회용품을 골라 주세요. 없으면 필요 없어요를 눌러 주세요.',
    payment: '화면에서 원하시는 결제 방법을 골라 주세요.',
    confirm: '메뉴, 금액, 결제 방법을 마지막으로 확인해 주세요.',
  }[step];
}

export const CONTROL_LABELS = {
  start_home:'처음으로', review_order:'주문 확인하기', cancel_options:'취소', clear_cart:'전체 삭제',
  return_to_menu:'메뉴로 돌아가기', checkout_back:'이전', continue_checkout:'다음',
  skip_supplies:'필요 없어요', complete_supplies:'선택 완료', dine_in:'매장에서 먹기',
  take_out:'포장해서 가져가기',
  change_dining:'이용 방법 변경', keep_order:'계속 주문하기', reset_order:'지우고 처음으로',
  add_selected:'주문 목록에 담기', close_checkout:'주문 확인 닫기',
};

export function textSizeControl(largeText) {
  return largeText
    ? { id:'default_text', label:'기본 크기', description:'글씨와 메뉴판을 기본 크기로 돌아가게 해요.', action:{ type:'set_large_text', enabled:false } }
    : { id:'large_text', label:'크게 보기', description:'글씨와 메뉴판을 크게 표시해요.', action:{ type:'set_large_text', enabled:true } };
}

export function previousCheckoutStep(step) {
  return CHECKOUT_STEPS[CHECKOUT_STEPS.indexOf(step) - 1];
}

function currentPhase(state) {
  if (state.confirmHome) return 'cancel_confirmation';
  if (state.checkout) return state.checkoutState.step;
  return state.selectedItem ? 'options' : state.screen;
}

function screenControls(state) {
  const control = (id, description, action) => ({ id, label: CONTROL_LABELS[id], description, action });
  const dining = [
    control('dine_in', '매장에서 먹는 주문으로 선택해요.', { type:'choose_dining_control', value:'매장 이용' }),
    control('take_out', '포장 주문으로 선택해요.', { type:'choose_dining_control', value:'포장' }),
  ];
  const phase = currentPhase(state);
  if (phase === 'home') return [textSizeControl(state.largeText), ...dining];
  if (phase === 'menu') return [
    textSizeControl(state.largeText),
    control('start_home', state.cart.length
      ? '시작 화면으로 돌아가기 전에 담은 메뉴를 지울지 먼저 확인해요.'
      : '시작 화면으로 돌아가요.', { type:'request_cancel' }),
    ...(state.cart.length ? [
      control('review_order', '담은 메뉴와 금액을 확인해요.', { type:'open_checkout' }),
      control('clear_cart', '담은 메뉴를 모두 삭제하고 현재 메뉴판에 머물러요.', { type:'clear_cart' }),
    ] : []),
  ];
  if (phase === 'options') return [
    control('cancel_options', '옵션 창을 닫고 메뉴판으로 돌아가요. 담은 메뉴는 그대로예요.', { type:'close_options' }),
    control('add_selected', '화면에서 선택한 옵션과 수량으로 주문 목록에 담아요.', { type:'add_items', items:[{
      menu_id:state.selectedItem.id, quantity:state.optionDraft.quantity,
      option_ids:Object.values(state.optionDraft.choices).filter(Boolean),
    }] }),
  ];
  if (phase === 'cancel_confirmation') return [
    control('keep_order', '담은 메뉴를 유지하고 메뉴판으로 돌아가요.', { type:'keep_order' }),
    control('reset_order', '담은 메뉴를 모두 지우고 시작 화면으로 돌아가요.', { type:'reset_order' }),
  ];
  const close = control('close_checkout', '결제 단계를 닫고 메뉴판으로 돌아가요. 담은 메뉴는 그대로예요.', { type:'close_checkout' });
  const back = control('checkout_back', '같은 주문에서 바로 이전 단계로 돌아가요.', { type:'previous_checkout' });
  const advance = control('continue_checkout', '같은 주문에서 다음 단계로 이동해요.', { type:'advance_checkout' });
  if (phase === 'review') return [
    close,
    control('return_to_menu', '담은 메뉴를 유지하고 메뉴판으로 돌아가요.', { type:'close_checkout' }),
    ...(state.dining
      ? [control('change_dining', '매장 이용과 포장 중에서 다시 고를 수 있어요.', { type:'change_dining_control' }), advance]
      : dining),
  ];
  if (phase === 'supplies') return [close, back,
    control('skip_supplies', '일회용품 없이 결제 방법 선택으로 이동해요.', { type:'skip_supplies' }),
    control('complete_supplies', '선택한 일회용품으로 결제 방법 선택에 넘어가요.', { type:'advance_checkout' }),
  ];
  if (phase === 'payment') return [close, back,
    ...PAYMENT_OPTIONS.map(({ id, label }) => ({
      id: 'pay_' + id, label, description: label + ' 결제 방법을 선택해요.',
      action: { type:'set_payment', value:id },
    })),
    ...(canAdvanceCheckout({ ...state.checkoutState, cart:state.cart, dining:state.dining }) ? [advance] : []),
  ];
  return [close, back];
}

function resetOrderState(state) {
  Object.assign(state, { resetOrder:true, screen:'home', menuView:{ category:'전체' }, cart:[],
    dining:null, selectedItem:null, optionDraft:EMPTY_OPTIONS, checkout:false, checkoutState:EMPTY_CHECKOUT,
    confirmHome:false, pending:null, voiceDraft:null, afterVoiceAdd:false, highlightedLine:null });
}

export function makeOrderTurn({ transcript, items, history, state }) {
  const { cart, checkout, checkoutState, dining, menuView, optionDraft, pending, selectedItem, voiceDraft } = state;
  const relevantIds = new Set(cart.map((item) => item.id));
  if (selectedItem) relevantIds.add(selectedItem.id);
  for (const entry of pending?.items ?? []) entry.menu_ids.forEach((id) => relevantIds.add(id));
  if (voiceDraft) {
    items.filter((item) => compact(item.name) === voiceDraft.name).forEach((item) => relevantIds.add(item.id));
  }
  const spoken = compact(transcript).replace(/아아(?=[0-9한두세네다여일아잔개]|$)/g, '아메리카노');
  const related = items.filter((item) => relevantIds.has(item.id));
  const mentioned = items.filter((item) => !relevantIds.has(item.id) && spoken.includes(compact(item.name)));
  const catalog = [...related, ...mentioned].slice(0, Math.max(20, related.length)).map((item) => ({
    menu_id: item.id, name: item.name, temperature: item.temperature ?? null, price: item.price ?? null,
    option_groups: (item.option_groups ?? []).map((group) => ({
      id: group.id, label: group.label, choices: group.choices.map(({ id, label, price }) => ({ id, label, price })),
    })),
  }));
  return {
    version: 1, transcript: transcript.trim(), history: history.slice(-8),
    state: {
      phase: currentPhase(state),
      large_text: Boolean(state.largeText),
      controls: screenControls(state).map(({ id, label, description }) => ({ id, label, description })),
      ...(cart.length ? { cart_quantity_buttons: CART_QUANTITY_BUTTONS } : {}),
      category: menuView.category, dining,
      cart: cart.map((item) => ({
        line_id: item.lineId, menu_id: item.id, name: item.name, temperature: item.temperature ?? null,
        quantity: item.quantity, price: item.price, option_ids: (item.selectedOptions ?? []).map((option) => option.choice_id),
      })),
      options: selectedItem ? { menu_id: selectedItem.id, quantity: optionDraft.quantity, option_ids: Object.values(optionDraft.choices).filter(Boolean) } : null,
      pending, rule_draft: voiceDraft,
      checkout: checkout ? { supplies: checkoutState.supplies, payment: checkoutState.payment } : null,
    },
    catalog,
    categories: ['전체', ...new Set(items.flatMap((item) => item.categories))],
  };
}

function selectedOptions(item, ids = []) {
  assertOrder(Array.isArray(ids) && ids.length <= 4 && new Set(ids).size === ids.length);
  const options = (item.option_groups ?? []).flatMap((group) => {
    const matching = group.choices.filter((choice) => ids.includes(choice.id));
    assertOrder(matching.length <= 1);
    return matching.map(({ id, label, price }) => ({ group_id: group.id, choice_id: id, label, price }));
  });
  assertOrder(options.length === ids.length);
  return options.sort((first, second) => first.choice_id.localeCompare(second.choice_id));
}

function pendingOrder(action, index) {
  assertOrder(PENDING_FIELDS.includes(action.field));
  const items = action.items ?? [];
  assertOrder(Array.isArray(items) && items.length <= 9);
  const draft = items.map(({ menu_ids, quantity }) => {
    assertOrder(Array.isArray(menu_ids) && menu_ids.length > 0 && menu_ids.length <= 8
      && new Set(menu_ids).size === menu_ids.length && menu_ids.every((id) => index.has(id)));
    assertOrder(quantity == null || validQuantity(quantity));
    return { menu_ids, quantity: quantity ?? null };
  });
  const labels = action.choices ?? [];
  assertOrder(Array.isArray(labels) && labels.length <= 4);
  return { field: action.field, items: draft, choices: [...new Set(labels.map((label) => boundedText(label, 32)))],
    ...(action.purpose === 'info' ? { purpose: 'info' } : {}) };
}

export function prepareOrderDecision({ decision, state, items }) {
  const index = new Map(items.map((item) => [item.id, item]));
  const categories = new Set(['전체', ...items.flatMap((item) => item.categories)]);
  assertOrder(decision && Array.isArray(decision.actions) && decision.actions.length <= 6);
  if (decision.actions.length === 0) {
    return { next: state, message: boundedText(decision.customer_reply, 280) };
  }
  const next = { ...state };
  const receipts = [];
  let message = '';
  for (const [position, requested] of decision.actions.entries()) {
    let action = requested;
    if (action?.type === 'press_control') {
      assertOrder(decision.actions.length === 1);
      const control = screenControls(next).find(({ id }) => id === action.control_id);
      assertOrder(control);
      action = control.action;
    }
    assertOrder(action && typeof action === 'object');
    message = '';
    const duringOrder = !next.confirmHome && !next.checkout;
    const fromControl = requested.type === 'press_control';
    switch (action.type) {
      case 'set_large_text':
        assertOrder(fromControl);
        next.largeText = action.enabled;
        message = action.enabled ? '글씨를 크게 표시했어요.' : '글씨를 기본 크기로 돌렸어요.';
        break;
      case 'inform':
        if (action.clear_info === true && next.pending?.purpose === 'info') next.pending = null;
        message = boundedText(action.text, 280);
        break;
      case 'ask':
        assertOrder(position === decision.actions.length - 1);
        next.pending = pendingOrder(action, index);
        if (next.screen === 'home' && next.pending.items.length) next.screen = 'menu';
        message = boundedText(action.text, 280);
        break;
      case 'show_category':
        assertOrder(!next.confirmHome && categories.has(action.category));
        Object.assign(next, { screen: 'menu', menuView: { category: action.category }, checkout: false,
          checkoutState: EMPTY_CHECKOUT, selectedItem: null, optionDraft: EMPTY_OPTIONS });
        message = (action.category === '신상품' ? '신메뉴' : action.category + ' 메뉴') + '를 보여드릴게요.';
        break;
      case 'set_dining':
        assertOrder(!next.confirmHome && DINING.includes(action.value));
        next.dining = action.value;
        receipts.push(action.value === '포장' ? '포장으로 골랐어요.' : '매장에서 드시는 걸로 골랐어요.');
        break;
      case 'open_options': {
        assertOrder(duringOrder && index.has(action.menu_id));
        Object.assign(next, { screen: 'menu', selectedItem: index.get(action.menu_id), optionDraft: EMPTY_OPTIONS });
        message = '필요한 옵션과 수량을 골라 주세요.';
        break;
      }
      case 'set_options': {
        assertOrder(duringOrder && next.selectedItem);
        const quantity = action.quantity ?? next.optionDraft.quantity;
        assertOrder(validQuantity(quantity));
        const options = selectedOptions(next.selectedItem, action.option_ids ?? Object.values(next.optionDraft.choices).filter(Boolean));
        next.optionDraft = { quantity, choices: Object.fromEntries(options.map((option) => [option.group_id, option.choice_id])) };
        message = '선택한 옵션과 수량을 화면에 반영했어요.';
        break;
      }
      case 'add_items': {
        assertOrder(duringOrder && Array.isArray(action.items) && action.items.length > 0 && action.items.length <= 9);
        const added = [];
        for (const requested of action.items) {
          const item = index.get(requested?.menu_id);
          assertOrder(item && validQuantity(requested.quantity));
          const options = selectedOptions(item, requested.option_ids);
          const lineId = cartLineId(item, options);
          const existing = next.cart.find((entry) => entry.lineId === lineId);
          assertOrder((existing?.quantity ?? 0) + requested.quantity <= 99);
          next.cart = addCartItem(next.cart, item, requested.quantity, options);
          next.highlightedLine = lineId;
          const temp = { ICE: '아이스 ', HOT: '핫 ' }[item.temperature] ?? '';
          const name = /^\((?:ICE|HOT)\)|^아이스|^핫/i.test(item.name) ? item.name : temp + item.name;
          added.push(name + ' ' + requested.quantity + (item.group === '푸드' ? '개' : '잔'));
        }
        Object.assign(next, { screen: 'menu', selectedItem: null, optionDraft: EMPTY_OPTIONS, pending: null, voiceDraft: null, afterVoiceAdd: true });
        receipts.push(added.join(', ') + ' 담았어요.');
        message = '더 필요한 거 있으세요?';
        break;
      }
      case 'set_cart_quantity': {
        const line = next.cart.find((entry) => entry.lineId === action.line_id);
        assertOrder(duringOrder && line && Number.isInteger(action.quantity) && action.quantity >= 0 && action.quantity <= 99);
        next.cart = action.quantity === 0 ? next.cart.filter((entry) => entry !== line)
          : next.cart.map((entry) => entry === line ? { ...entry, quantity: action.quantity } : entry);
        next.highlightedLine = action.quantity ? line.lineId : null;
        if (next.pending?.field === 'cart_line') next.pending = null;
        receipts.push(action.quantity ? line.name + ' ' + action.quantity + (line.group === '푸드' ? '개' : '잔') + '으로 바꿨어요.'
          : line.name + ' 항목을 뺐어요.');
        break;
      }
      case 'open_checkout':
        assertOrder(duringOrder && next.cart.length > 0);
        Object.assign(next, { screen: 'menu', selectedItem: null, optionDraft: EMPTY_OPTIONS, pending: null,
          voiceDraft: null, afterVoiceAdd: false, checkout: true, checkoutState: EMPTY_CHECKOUT });
        message = checkoutGuide('review', next.dining);
        break;
      case 'clear_cart':
        assertOrder(fromControl);
        Object.assign(next, { cart:[], highlightedLine:null, pending:null, voiceDraft:null, afterVoiceAdd:false });
        message = '담아 두신 메뉴를 모두 지웠어요.';
        break;
      case 'request_cancel':
        assertOrder(!next.confirmHome && position === decision.actions.length - 1);
        if (next.cart.length === 0) resetOrderState(next);
        else Object.assign(next, { checkout: false, selectedItem: null, confirmHome: true, pending: null });
        message = '담은 메뉴를 지우고 처음으로 갈까요?';
        break;
      case 'choose_dining_control':
        assertOrder(fromControl);
        next.dining = action.value;
        next.screen = 'menu';
        message = next.checkout ? '이용 방법을 골랐어요. 주문 내역을 확인하고 다음을 눌러 주세요.' : '드시고 싶은 메뉴를 골라 주세요.';
        break;
      case 'change_dining_control':
        assertOrder(fromControl);
        next.dining = null;
        message = '매장에서 드실지, 포장하실지 골라 주세요.';
        break;
      case 'close_options':
        assertOrder(fromControl);
        Object.assign(next, { selectedItem:null, optionDraft:EMPTY_OPTIONS });
        message = '메뉴판으로 돌아왔어요.';
        break;
      case 'close_checkout':
        assertOrder(fromControl);
        next.checkout = false;
        message = '메뉴판으로 돌아왔어요. 더 담으실 메뉴를 골라 주세요.';
        break;
      case 'keep_order':
        assertOrder(fromControl);
        next.confirmHome = false;
        message = '담은 메뉴를 유지했어요.';
        break;
      case 'reset_order':
        assertOrder(fromControl);
        resetOrderState(next);
        message = '처음 화면으로 돌아왔어요.';
        break;
      case 'previous_checkout': {
        assertOrder(fromControl);
        const step = previousCheckoutStep(next.checkoutState.step);
        next.checkoutState = { ...next.checkoutState, step };
        message = checkoutGuide(step, next.dining);
        break;
      }
      case 'skip_supplies':
        assertOrder(fromControl);
        next.checkoutState = { ...next.checkoutState, supplies:[], step:'payment' };
        message = checkoutGuide('payment', next.dining);
        break;
      case 'set_supplies': {
        const ids = action.ids;
        assertOrder(next.checkout && next.checkoutState.step === 'supplies' && Array.isArray(ids)
          && new Set(ids).size === ids.length && ids.every((id) => SUPPLIES.some(([key]) => key === id))
          && !(ids.includes('self') && ids.length > 1));
        next.checkoutState = { ...next.checkoutState, supplies: ids };
        message = '일회용품 선택을 반영했어요.';
        break;
      }
      case 'set_payment':
        assertOrder(next.checkout && next.checkoutState.step === 'payment' && paymentLabel(action.value));
        next.checkoutState = { ...next.checkoutState, payment: action.value };
        message = paymentLabel(action.value) + '로 골랐어요. 결제 예정 금액을 확인해 주세요.';
        break;
      case 'advance_checkout': {
        assertOrder(next.checkout && canAdvanceCheckout({ ...next.checkoutState, cart: next.cart, dining: next.dining }));
        const step = CHECKOUT_STEPS[CHECKOUT_STEPS.indexOf(next.checkoutState.step) + 1];
        next.checkoutState = { ...next.checkoutState, step };
        message = checkoutGuide(step, next.dining);
        break;
      }
      default:
        assertOrder(false);
    }
  }
  if (decision.customer_reply != null) message = boundedText(decision.customer_reply, 280);
  // 외국어 손님에게는 한국어 자동 완료 안내 대신 손님 언어로 쓴 안내만 보여 준다.
  if (message && !/[가-힣]/.test(message)) return { next, message };
  return { next, message: [...receipts, message].filter(Boolean).join(' ') };
}

export async function getOrderDecision(turn, signal) {
  const response = await fetch('/api/assistant/turn', {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(turn),
  });
  if (!response.ok) throw new Error('주문 도우미 연결에 실패했습니다.');
  const result = await response.json();
  assertOrder(result && result.version === 1 && ['rules', 'decision'].includes(result.mode));
  return result;
}
