import type { CheckoutState, CheckoutStep, PaymentMethod, Supply } from '../checkout/types';
import type { CartLine, Dining, HistoryTurn, KioskState, MenuItem, OptionDraft } from './types';

export const EMPTY_OPTIONS: OptionDraft;
export const EMPTY_CHECKOUT: CheckoutState;
export const CART_QUANTITY_BUTTONS: {
  decrease: string; increase: string; maximum: number;
  screens: Record<'menu' | 'review', { location: string; minimum: number }>;
};
export const SUPPLIES: [Supply, string][];
export const CONTROL_LABELS: Record<'start_home' | 'review_order' | 'cancel_options' | 'clear_cart' | 'return_to_menu'
  | 'checkout_back' | 'continue_checkout' | 'skip_supplies' | 'complete_supplies' | 'dine_in' | 'take_out'
  | 'change_dining' | 'keep_order' | 'reset_order' | 'add_selected' | 'close_checkout', string>;
export type ScreenControl = keyof typeof CONTROL_LABELS | `pay_${PaymentMethod}`;
export type OrderDecision = { actions: unknown[]; customer_reply?: string };
type TurnInput = { transcript: string; items: MenuItem[]; history: HistoryTurn[]; state: KioskState };
export function canAdvanceCheckout(input: CheckoutState & { cart: CartLine[]; dining: Dining | null }): boolean;
export function checkoutGuide(step: CheckoutStep, dining: Dining | null): string;
export function textSizeControl(largeText: boolean): { label: string };
export function makeOrderTurn(input: TurnInput): object;
export function prepareOrderDecision(input: { decision: OrderDecision; state: KioskState; items: MenuItem[] }):
  { next: KioskState & { resetOrder?: boolean }; message: string };
export function getOrderDecision(turn: object, signal: AbortSignal): Promise<{ mode: 'rules' } | (OrderDecision & { mode: 'decision' })>;
