import { useEffect, useRef } from 'react';
import type { Dispatch, ReactNode, SetStateAction } from 'react';
import type { CartLine, Dining, SelectedOption } from '../order/types';
import type { ScreenControl } from '../order/orderAssistant.js';
import type { CheckoutState, CheckoutStep, Receipt, Supply } from './types';
import Button from '../../ui/Button';
import Dialog from '../../ui/Dialog';
import QuantityControl from '../../ui/QuantityControl';
import { CART_QUANTITY_BUTTONS, canAdvanceCheckout, CONTROL_LABELS, SUPPLIES } from '../order/orderAssistant.js';
import { PAYMENT_OPTIONS, paymentLabel } from './payment.js';
import '../../styles/checkout.css';

const PRICE = (value: number | null) => value !== null && Number.isFinite(value) ? `${value.toLocaleString('ko-KR')}원` : '가격 미확인';
const LABELS = { review: '주문을 확인해 주세요', supplies: '필요한 일회용품을 골라 주세요', payment: '결제 방법을 골라 주세요', confirm: '결제 내용을 확인해 주세요' };
const STEPS: [CheckoutStep, string][] = [['review', '주문 확인'], ['supplies', '일회용품'], ['payment', '결제 방법'], ['confirm', '최종 확인']];
const supplyName = (key: Supply) => SUPPLIES.find(([value]) => value === key)?.[1] || key;
const optionText = (option: SelectedOption | string) => {
  if (typeof option === 'string') return option;
  if (!option || !option.label) return '';
  return `${option.label}${Number.isFinite(option.price) && option.price > 0 ? ` (+${PRICE(option.price)})` : ''}`;
};

type ChangeQuantity = (lineId: string, delta: number) => void;

function OrderRows({ cart, onQuantityChange }: { cart: CartLine[]; onQuantityChange?: ChangeQuantity }) {
  const { decrease, increase, maximum, screens: { review: { minimum } } } = CART_QUANTITY_BUTTONS;
  return <div className="ck-order-list">{cart.map((item) => {
    const options = (item.selectedOptions || []).map(optionText).filter(Boolean);
    const temperature = /^\((?:ICE|HOT)\)/i.test(item.name) || !item.temperature ? null : { ICE: '아이스', HOT: '핫' }[item.temperature];
    const details = [temperature, ...options].filter(Boolean);
    const lineId = item.lineId || item.id;
    const label = [item.name, ...details].join(' · ');
    return <div className={`ck-order-row${onQuantityChange ? ' ck-editable-row' : ''}`} key={lineId}>
      <div className="ck-order-item"><strong>{item.name}</strong>{details.length > 0 && <span>{details.join(' · ')}</span>}</div>
      {onQuantityChange ? <QuantityControl className="ck-quantity" label={`${label} 수량`}
        decreaseLabel={`${label} 한 개 줄이기`} increaseLabel={`${label} 한 개 늘리기`}
        canDecrease={item.quantity > minimum} canIncrease={item.quantity < maximum}
        decrease={decrease} increase={increase} onChange={(delta) => onQuantityChange(lineId, delta)}>
        <span>{item.quantity}개</span>
      </QuantityControl> : <span>{item.quantity}개</span>}
      <b>{PRICE(item.price !== null && Number.isFinite(item.price) ? item.price * item.quantity : null)}</b>
    </div>;
  })}</div>;
}

type Props = {
  cart: CartLine[];
  dining: Dining | null;
  onDiningChange: (dining: Dining | null) => void;
  onQuantityChange: ChangeQuantity;
  onClose: () => void;
  onControl: (control: ScreenControl) => void;
  onPay: () => void;
  onFinish: () => void;
  guide: ReactNode;
  checkoutState: CheckoutState;
  setCheckoutState: Dispatch<SetStateAction<CheckoutState>>;
  receipt: Receipt | null;
  submitting: boolean;
  paymentError: string;
};

export default function CheckoutFlow({ cart, dining, onDiningChange, onQuantityChange, onClose, onControl, onPay, onFinish, guide, checkoutState, setCheckoutState, receipt, submitting, paymentError }: Props) {
  const { step, supplies, payment } = checkoutState;
  const completed = Boolean(receipt);
  const count = cart.reduce((sum, item) => sum + item.quantity, 0);
  const allPriced = cart.length > 0 && cart.every((item) => Number.isFinite(item.price));
  const total = allPriced ? PRICE(cart.reduce((sum, item) => sum + (item.price ?? 0) * item.quantity, 0)) : '총액 미확인';
  const content = useRef<HTMLDivElement>(null);
  useEffect(() => {
    content.current?.scrollTo({ top: 0 });
  }, [step, completed]);

  const toggleSupply = (key: Supply) => setCheckoutState((previous) => {
    const current = previous.supplies;
    const next = current.filter((entry) => entry !== 'self' && entry !== key);
    const supplies = key === 'self' ? (current.includes(key) ? [] : [key])
      : (current.includes(key) ? next : [...next, key]);
    return { ...previous, supplies };
  });

  return <Dialog backdrop="ck-overlay" className="ck-dialog" titleId="ck-title" busy={submitting}
    focusKey={completed ? 'completed' : step} onClose={() => { if (!submitting && !completed) onClose(); }}>
      <header className="ck-header">
        <div><span className="ck-eyebrow">CAIFE 주문</span><h2 id="ck-title">{completed ? '결제가 완료됐어요' : LABELS[step]}</h2></div>
        {!completed && <Button type="button" className="ck-close" disabled={submitting} aria-label={CONTROL_LABELS.close_checkout} onClick={() => onControl('close_checkout')}>×</Button>}
      </header>
      {receipt ? <>
        <div className="ck-content ck-receipt" ref={content}>
          <div className="ck-done-mark" aria-hidden="true">✓</div>
          <div className="ck-receipt-label">주문번호</div>
          <strong className="ck-receipt-number">{receipt.order_number}</strong>
          <div className="ck-summary">
            <p><span>결제 방법</span><strong>{paymentLabel(receipt.payment_method)}</strong></p>
            <p><span>결제 금액</span><strong>{PRICE(receipt.total)}</strong></p>
          </div>
        </div>
        <footer className="ck-footer"><div className="ck-actions"><Button className="ck-primary" onClick={onFinish}>처음으로</Button></div></footer>
      </> : <>
      <ol className="ck-progress" aria-label="주문 진행 단계">{STEPS.map(([key, label], index) => <li key={key} className={step === key ? 'current' : ''} aria-current={step === key ? 'step' : undefined}><span>{index + 1}</span>{label}</li>)}</ol>
      <div className="ck-content" ref={content}>
        {step === 'review' && <>
          <p className="ck-help">메뉴와 이용 방법을 확인해 주세요.</p>
          <OrderRows cart={cart} onQuantityChange={onQuantityChange}/>
          <div className="ck-total" aria-live="polite" aria-atomic="true"><span>총 {count}개</span><strong>{total}</strong></div>
          {dining ? <div className="ck-summary"><p><span>이용 방법</span><strong>{dining}</strong></p></div> : <div className="ck-choice-grid"><Button className="ck-choice" onClick={() => onDiningChange('매장 이용')}><strong>매장에서 먹기</strong></Button><Button className="ck-choice ck-primary" onClick={() => onDiningChange('포장')}><strong>포장해서 가져가기</strong></Button></div>}
        </>}
        {step === 'supplies' && <>
          <p className="ck-help">필요한 항목을 골라 주세요. 필요하지 않으면 선택하지 않아도 돼요.</p>
          <div className="ck-check-list">{SUPPLIES.map(([key, label]) => <label key={key} className="ck-check"><input type="checkbox" checked={supplies.includes(key)} onChange={() => toggleSupply(key)}/><span>{label}</span></label>)}</div>
        </>}
        {step === 'payment' && <>
          <div className="ck-payment-grid" role="group" aria-label="결제 방법">
            {PAYMENT_OPTIONS.map(({ id, label }) => (
              <Button key={id} type="button"
                className={'ck-select ck-payment-method' + (id === 'card' ? ' ck-payment-card' : '') + (payment === id ? ' selected' : '')}
                aria-pressed={payment === id} onClick={() => onControl(`pay_${id}`)}>
                {label}
              </Button>
            ))}
          </div>
          <div className="ck-total"><span>결제 예정 금액</span><strong>{total}</strong></div>
        </>}
        {step === 'confirm' && <>
          <p className="ck-help">선택한 메뉴와 결제 방법을 확인해 주세요.</p>
          <OrderRows cart={cart}/>
          <div className="ck-summary ck-final-summary"><p><span>이용 방법</span><strong>{dining}</strong></p><p><span>일회용품</span><strong>{supplies.length ? supplies.map(supplyName).join(', ') : '선택 안 함'}</strong></p><p><span>결제 방법</span><strong>{paymentLabel(payment)}</strong></p><p><span>총 {count}개</span><strong>{total}</strong></p></div>
          {paymentError && <p className="ck-error" role="alert">{paymentError}</p>}
        </>}
      </div>
      <footer className="ck-footer">
        {!submitting && guide}
        {step === 'review' && <div className="ck-actions">
          <Button className="ck-secondary" onClick={() => onControl('return_to_menu')}>{CONTROL_LABELS.return_to_menu}</Button>
          {dining && <>
            <Button className="ck-secondary" onClick={() => onDiningChange(null)}>이용 방법 변경</Button>
            <Button className="ck-primary" onClick={() => onControl('continue_checkout')}>{CONTROL_LABELS.continue_checkout}</Button>
          </>}
        </div>}
        {step === 'supplies' && <div className="ck-actions">
          <Button className="ck-secondary" onClick={() => onControl('checkout_back')}>{CONTROL_LABELS.checkout_back}</Button>
          <Button className="ck-secondary" onClick={() => onControl('skip_supplies')}>{CONTROL_LABELS.skip_supplies}</Button>
          <Button className="ck-primary" onClick={() => onControl('complete_supplies')}>{CONTROL_LABELS.complete_supplies}</Button>
        </div>}
        {step === 'payment' && <div className="ck-actions">
          <Button className="ck-secondary" onClick={() => onControl('checkout_back')}>{CONTROL_LABELS.checkout_back}</Button>
          <Button className="ck-primary" disabled={!canAdvanceCheckout({ ...checkoutState, cart, dining })} onClick={() => onControl('continue_checkout')}>{CONTROL_LABELS.continue_checkout}</Button>
        </div>}
        {step === 'confirm' && <>
          <div className="ck-actions">
            <Button className="ck-secondary" disabled={submitting} onClick={() => onControl('checkout_back')}>{CONTROL_LABELS.checkout_back}</Button>
            <Button className="ck-primary" disabled={submitting} onClick={onPay}>{submitting ? '결제 처리 중…' : '결제하기'}</Button>
          </div>

        </>}
      </footer>
      </>}
    </Dialog>;
}
