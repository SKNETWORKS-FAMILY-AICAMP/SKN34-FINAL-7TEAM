import type { ReactNode } from 'react';
import Button from '../../ui/Button';
import QuantityControl from '../../ui/QuantityControl';
import { Icon, Mascot } from '../voice/OrderGuide';
import { textSizeControl } from './orderAssistant.js';
import type { CartLine, Dining } from './types';

type Props = {
  largeText: boolean;
  setLargeText: (enabled: boolean) => void;
  slow: boolean;
  setSlow: (enabled: boolean) => void;
  cameraEnabled: boolean;
  toggleCamera: () => void;
  microphoneToggle: ReactNode;
  voiceFeedback: ReactNode;
  assistantChoices: ReactNode;
  selectDining: (mode: Dining) => void;
  cart: CartLine[];
  clearCart: () => void;
  adjustCartQuantity: (lineId: string, delta: number) => void;
  openCheckout: () => void;
};

const priceText = (price: number | null) => typeof price === 'number' ? `${price.toLocaleString('ko-KR')}원` : '가격 미확인';

export default function HomeScreen({
  largeText, setLargeText, slow, setSlow, cameraEnabled, toggleCamera, microphoneToggle,
  voiceFeedback, assistantChoices, selectDining, cart, clearCart, adjustCartQuantity, openCheckout,
}: Props) {
  const count = cart.reduce((sum, item) => sum + item.quantity, 0);
  const total = cart.every((item) => typeof item.price === 'number')
    ? priceText(cart.reduce((sum, item) => sum + (item.price ?? 0) * item.quantity, 0))
    : '총액 미확인';
  return <>
      <header className="kiosk-header">
        <div className="logo-mark"><Icon name="cup" size={25}/></div>
        <div className="logo-text"><strong>CAIFE</strong><span>말과 터치로 편하게 주문해요</span></div>
        <div className="header-tools">
          <Button className="control-button" aria-pressed={largeText} onClick={() => setLargeText(!largeText)}>가가 <span>{textSizeControl(largeText).label}</span></Button>
          <Button className="control-button" aria-pressed={slow} onClick={() => setSlow(!slow)}><Icon name="volume" size={20}/><span>{slow ? '보통 속도' : '천천히 듣기'}</span></Button>
          <Button type="button" className="control-button camera-toggle" role="switch" aria-label="카메라 접근 감지" aria-checked={cameraEnabled} onClick={toggleCamera}>카메라 {cameraEnabled ? '켜짐' : '꺼짐'}</Button>
          {microphoneToggle}
        </div>
      </header>
      <main className="kiosk-main"><section className="home-screen">
        <div className="assistant-stage">
          <div className="mascot-halo"><Mascot/></div>
          <div className="dialogue-card">
            <span className="dialogue-label"><span className="dialogue-dot"/> CAIFE 안내</span>
            <div className="dialogue-log"><h1>어서 오세요!<br/>주문 도와드릴게요.</h1></div>
            {voiceFeedback}
            {assistantChoices}
          </div>
        </div>
        <div className="home-actions">
          <Button className="dining-button store-button" onClick={() => selectDining('매장 이용')}><span className="dining-icon"><Icon name="store" size={42}/></span><strong>매장에서 먹기</strong></Button>
          <Button className="dining-button takeaway-button" onClick={() => selectDining('포장')}><span className="dining-icon"><Icon name="bag" size={42}/></span><strong>포장해서 가져가기</strong></Button>
        </div>
      </section></main>
      {cart.length > 0 && <section className="cart-bar" aria-label="주문 목록">
        <div className="cart-head">
          <div><span className="cart-icon"><Icon name="bag" size={21}/></span><strong>주문 목록</strong><span className="cart-count">{count}개</span></div>
          <Button className="clear-button" onClick={clearCart}>전체 비우기</Button>
        </div>
        <div className="cart-content">
          <div className="cart-items">{cart.map((item) => {
            const lineId = item.lineId || item.id;
            return <div className="cart-item" key={lineId}>
              <div className="cart-item-copy"><strong>{item.name}</strong><span>{item.quantity}개 · {priceText(item.price)}</span></div>
              <QuantityControl className="cart-item-controls" buttonClassName="qty-button" decreaseLabel={`${item.name} 한 개 줄이기`}
                increaseLabel={`${item.name} 한 개 추가`} onChange={(delta) => adjustCartQuantity(lineId, delta)}>
                <span>{item.quantity}</span>
              </QuantityControl>
            </div>;
          })}</div>
          <div className="cart-summary">
            <div className="cart-total"><span>주문 금액</span><strong>{total}</strong></div>
            <Button className="checkout-button" onClick={openCheckout}>주문 확인 <Icon name="arrow" size={22}/></Button>
          </div>
        </div>
      </section>}
    </>;
}
