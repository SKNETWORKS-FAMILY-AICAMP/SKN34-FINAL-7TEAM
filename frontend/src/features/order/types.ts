import type { CheckoutState } from '../checkout/types';

export type Dining = '매장 이용' | '포장';
export type LoadState = 'loading' | 'ready' | 'error';
export type Temperature = 'ICE' | 'HOT';
export type OptionChoice = { id: string; label: string; price: number };
export type MenuItem = {
  id: string;
  name: string;
  categories: string[];
  price: number | null;
  temperature?: Temperature | null;
  group?: string;
  is_new?: boolean;
  name_en?: string | null;
  description_raw?: string | null;
  caffeine_raw?: string | null;
  quality_flags?: string[] | null;
  serving_size_raw?: string | null;
  calories_raw?: string | null;
  sugar_raw?: string | null;
  allergen_raw?: string | null;
  option_groups?: { id: string; label: string; choices: OptionChoice[] }[];
};
export type SelectedOption = { group_id: string; choice_id: string; label: string; price: number };
export type CartLine = MenuItem & {
  lineId: string;
  quantity: number;
  basePrice?: number | null;
  selectedOptions?: SelectedOption[];
};
export type OptionDraft = { quantity: number; choices: Record<string, string | null> };
export type MenuView = { category: string };
export type VoiceDraft = {
  name: string;
  temperature?: Temperature;
  count?: number | null;
  displayName?: string;
  waitingFor?: 'temperature' | 'quantity' | null;
};
export type AssistantPending = {
  field: string;
  items: { menu_ids: string[]; quantity: number | null }[];
  choices: string[];
  purpose?: 'info';
};
export type HistoryTurn = { role: 'assistant' | 'customer'; text: string };
export type KioskState = {
  screen: 'home' | 'menu';
  menuView: MenuView;
  selectedItem: MenuItem | null;
  optionDraft: OptionDraft;
  highlightedLine: string | null;
  cart: CartLine[];
  dining: Dining | null;
  checkout: boolean;
  checkoutState: CheckoutState;
  confirmHome: boolean;
  voiceDraft: VoiceDraft | null;
  pending: AssistantPending | null;
  afterVoiceAdd: boolean;
  largeText: boolean;
};
