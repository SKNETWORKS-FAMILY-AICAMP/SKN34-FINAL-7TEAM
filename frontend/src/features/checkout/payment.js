export const PAYMENT_OPTIONS = [
  { id: 'card', label: '신용·체크카드' },
  { id: 'naverpay', label: '네이버페이' },
  { id: 'kakaopay', label: '카카오페이' },
  { id: 'tosspay', label: '토스페이' },
  { id: 'quick_transfer', label: '퀵계좌이체' },
  { id: 'virtual_account', label: '가상계좌' },
  { id: 'mobile', label: '휴대폰' },
];

export const paymentLabel = (id) => PAYMENT_OPTIONS.find((option) => option.id === id)?.label ?? '';
const RECEIPT_KEY = 'caife.checkout.receipt';
const ATTEMPT_KEY = 'caife.checkout.attempt';

function readSession(key) {
  try {
    return JSON.parse(window.sessionStorage.getItem(key));
  } catch {
    return null;
  }
}

export function readOrderReceipt() {
  const receipt = readSession(RECEIPT_KEY);
  return receipt?.order_number && receipt.status === 'completed' ? receipt : null;
}

export function clearOrderReceipt() {
  try {
    window.sessionStorage.removeItem(RECEIPT_KEY);
    window.sessionStorage.removeItem(ATTEMPT_KEY);
  } catch {
    // Checkout still works in a tab with browser storage disabled.
  }
}

export async function completeCheckout({ cart, dining, checkoutState }, attemptRef) {
  const payload = {
    dining,
    items: cart.map((item) => ({
      menu_id: item.id,
      quantity: item.quantity,
      options: (item.selectedOptions ?? []).map((option) => option.choice_id).sort(),
    })),
    supplies: [...checkoutState.supplies].sort(),
    payment_method: checkoutState.payment,
    expected_total: cart.reduce((total, item) => total + item.price * item.quantity, 0),
  };
  const fingerprint = JSON.stringify(payload);
  const previous = attemptRef.current ?? readSession(ATTEMPT_KEY);
  const requestId = previous?.fingerprint === fingerprint ? previous.requestId : crypto.randomUUID();
  attemptRef.current = { requestId, fingerprint };
  try {
    window.sessionStorage.setItem(ATTEMPT_KEY, JSON.stringify(attemptRef.current));
  } catch {
    // The in-memory request ID still protects retries in this page.
  }

  const response = await fetch('/api/orders/complete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ request_id: requestId, ...payload }),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || result?.status !== 'completed' || !result.order_number) {
    throw new Error(typeof result?.detail === 'string' ? result.detail : '주문을 완료하지 못했어요. 다시 시도해 주세요.');
  }
  try {
    window.sessionStorage.setItem(RECEIPT_KEY, JSON.stringify(result));
  } catch {
    // A successful order can still be shown in the current page.
  }
  return result;
}
