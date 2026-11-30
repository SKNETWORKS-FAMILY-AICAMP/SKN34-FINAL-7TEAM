import type { RefObject } from 'react';
import type { CartLine, Dining } from '../order/types';
import type { CheckoutState, PaymentAttempt, PaymentMethod, Receipt } from './types';

export const PAYMENT_OPTIONS: { id: PaymentMethod; label: string }[];
export function paymentLabel(id: PaymentMethod | null): string;
export function readOrderReceipt(): Receipt | null;
export function clearOrderReceipt(): void;
export function completeCheckout(
  input: { cart: CartLine[]; dining: Dining | null; checkoutState: CheckoutState },
  attemptRef: RefObject<PaymentAttempt | null>,
): Promise<Receipt>;
