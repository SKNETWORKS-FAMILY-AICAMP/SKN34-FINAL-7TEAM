import { useRef, useState } from 'react';
import { EMPTY_CHECKOUT } from '../order/orderAssistant.js';
import type { CartLine, Dining } from '../order/types';
import { clearOrderReceipt, completeCheckout, readOrderReceipt } from './payment.js';
import type { CheckoutState, PaymentAttempt } from './types';

type Input = {
  cart: CartLine[];
  dining: Dining | null;
  onStart: () => void;
  onComplete: (message: string) => void;
  onFinish: () => void;
};

export function useCheckout() {
  const [checkout, setCheckout] = useState(false);
  const [checkoutState, setCheckoutState] = useState<CheckoutState>(EMPTY_CHECKOUT);
  const [receipt, setReceipt] = useState(readOrderReceipt);
  const [submitting, setSubmitting] = useState(false);
  const [paymentError, setPaymentError] = useState('');
  const paymentBusy = useRef(false);
  const paymentAttempt = useRef<PaymentAttempt | null>(null);
  const leftDuringCheckout = useRef(false);

  function finish(onFinish: Input['onFinish']) {
    leftDuringCheckout.current = false;
    clearOrderReceipt();
    paymentAttempt.current = null;
    setReceipt(null);
    setPaymentError('');
    onFinish();
  }

  async function submit({ cart, dining, onStart, onComplete, onFinish }: Input) {
    if (paymentBusy.current || receipt || checkoutState.step !== 'confirm') return;
    paymentBusy.current = true;
    leftDuringCheckout.current = false;
    setSubmitting(true);
    setPaymentError('');
    onStart();
    try {
      const completedOrder = await completeCheckout({ cart, dining, checkoutState }, paymentAttempt);
      if (!leftDuringCheckout.current) {
        setReceipt(completedOrder);
        onComplete('결제가 완료됐어요. 주문번호는 ' + completedOrder.order_number.split('').join(' ') + '번이에요.');
      }
    } catch (error) {
      if (!leftDuringCheckout.current) {
        setPaymentError(error instanceof Error && !(error instanceof TypeError)
          ? error.message
          : '주문을 저장하지 못했어요. 결제하기를 다시 눌러 주세요.');
      }
    } finally {
      paymentBusy.current = false;
      setSubmitting(false);
      if (leftDuringCheckout.current) finish(onFinish);
    }
  }

  return { checkout, setCheckout, checkoutState, setCheckoutState, receipt, submitting, paymentError,
    paymentBusy, leftDuringCheckout, submit, finish };
}
