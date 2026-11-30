export type CheckoutStep = 'review' | 'supplies' | 'payment' | 'confirm';
export type Supply = 'straw' | 'bag' | 'self';
export type PaymentMethod = 'card' | 'naverpay' | 'kakaopay' | 'tosspay' | 'quick_transfer' | 'virtual_account' | 'mobile';
export type CheckoutState = { step: CheckoutStep; supplies: Supply[]; payment: PaymentMethod | null };
export type Receipt = { status: 'completed'; order_number: string; payment_method: PaymentMethod; total: number };
export type PaymentAttempt = { requestId: string; fingerprint: string };
