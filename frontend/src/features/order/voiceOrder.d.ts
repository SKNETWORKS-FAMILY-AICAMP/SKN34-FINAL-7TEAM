import type { CartLine, MenuItem, SelectedOption, VoiceDraft } from './types';

export function addCartItem(cart: CartLine[], item: MenuItem, quantity: number, selectedOptions?: SelectedOption[]): CartLine[];
export function cartLineId(item: MenuItem, options: SelectedOption[]): string;
export function categoryFromSpeech(transcript: string, items: MenuItem[]): string | null;
export function preferredKoreanVoice(voices: SpeechSynthesisVoice[]): SpeechSynthesisVoice | undefined;
export function interpretVoiceOrder(transcript: string, items: MenuItem[], draft: VoiceDraft | null):
  { item: MenuItem; count: number; draft?: never; message?: never } |
  { item?: never; count?: never; draft?: VoiceDraft; message: string };
