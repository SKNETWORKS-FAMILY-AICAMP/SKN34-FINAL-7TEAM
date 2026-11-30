import { useCallback, useEffect, useEffectEvent, useLayoutEffect, useRef, useState } from 'react';
import HomeScreen from './features/order/HomeScreen';
import { useMenu } from './features/order/useMenu';
import MenuKiosk from './features/order/MenuKiosk';
import CheckoutFlow from './features/checkout/CheckoutFlow';
import { useCheckout } from './features/checkout/useCheckout';
import { addCartItem, cartLineId, categoryFromSpeech, interpretVoiceOrder } from './features/order/voiceOrder.js';
import { observeApproach } from './features/voice/approachCamera.js';
import { useVoice } from './features/voice/useVoice';
import { Icon, OrderGuide } from './features/voice/OrderGuide';
import { CART_QUANTITY_BUTTONS, EMPTY_CHECKOUT, EMPTY_OPTIONS, checkoutGuide, getOrderDecision, makeOrderTurn, prepareOrderDecision } from './features/order/orderAssistant.js';
import type { OrderDecision, ScreenControl } from './features/order/orderAssistant.js';
import type { AssistantPending, CartLine, Dining, HistoryTurn, KioskState, MenuItem, SelectedOption, VoiceDraft } from './features/order/types';
import type { VoicePhase } from './features/voice/types';
import Button from './ui/Button';
import Dialog from './ui/Dialog';
import type { ReactNode } from 'react';

const VOICE_GREETING = '어서 오세요! 주문 도와드릴게요.';
const VOICE_INDICATORS: Partial<Record<VoicePhase, string>> = {
  starting: '마이크 준비 중',
  thinking: '주문 내용 확인 중',
};
const START_WITH_CAMERA = new URLSearchParams(window.location.search).get('approach') !== 'off';

function ResetOrderDialog({ onCancel, onConfirm, guide }: { onCancel: () => void; onConfirm: () => void; guide: ReactNode }) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  return <Dialog backdrop="modal-backdrop" className="review-modal home-reset-dialog" titleId="home-reset-title"
    descriptionId="home-reset-description" initialFocus={cancelRef} onClose={onCancel}>
    <h2 id="home-reset-title">처음으로 돌아갈까요?</h2>
    <p id="home-reset-description">처음으로 돌아가면 선택한 메뉴가 모두 삭제돼요.</p>
    {guide}
    <div className="home-reset-actions">
      <Button ref={cancelRef} className="home-reset-cancel" onClick={onCancel}>계속 주문하기</Button>
      <Button className="home-reset-confirm" onClick={onConfirm}>지우고 처음으로</Button>
    </div>
  </Dialog>;
}

export default function App() {
  const { items, loadState, retry } = useMenu();
  const [screen, setScreen] = useState<KioskState['screen']>('home');
  const [menuView, setMenuView] = useState({ category: '전체' });
  const [selectedItem, setSelectedItem] = useState<MenuItem | null>(null);
  const [optionDraft, setOptionDraft] = useState(EMPTY_OPTIONS);
  const [highlightedLine, setHighlightedLine] = useState<string | null>(null);
  const [cart, setCart] = useState<CartLine[]>([]);
  const [dining, setDining] = useState<Dining | null>(null);
  const [confirmHome, setConfirmHome] = useState(false);
  const [largeText, setLargeText] = useState(false);
  const [slow, setSlow] = useState(false);
  const [voiceDraft, setVoiceDraft] = useState<VoiceDraft | null>(null);
  const [assistantPending, setAssistantPending] = useState<AssistantPending | null>(null);
  const [afterVoiceAdd, setAfterVoiceAdd] = useState(false);
  const [chooseVoiceDining, setChooseVoiceDining] = useState(false);
  const [cameraEnabled, setCameraEnabled] = useState(START_WITH_CAMERA);
  const assistantRequest = useRef<AbortController | null>(null);
  const orderHistory = useRef<HistoryTurn[]>([]);
  const [greetingPending, setGreetingPending] = useState(false);
  const { checkout, setCheckout, checkoutState, setCheckoutState, receipt, submitting, paymentError,
    paymentBusy, leftDuringCheckout, submit, finish } = useCheckout();
  const { speaking, audioStatus, voicePhase, setVoicePhase, heard, setHeard, voiceMessage, setVoiceMessage,
    microphoneEnabled, toggleMicrophone, recognitionSupported, automaticSession, silenceRetries, customerPresent,
    cancelRecognition, cancelSpeech, stopAutomaticSession, speak, stopSpeech } = useVoice({
    slow,
    canStart: () => !assistantRequest.current && !paymentBusy.current && !receipt,
    onTranscript: handleAssistantTurn,
  });

  useEffect(() => () => {
    const pendingRequest = assistantRequest.current;
    assistantRequest.current = null;
    pendingRequest?.abort();
  }, []);

  const cancelAssistantRequest = useCallback(() => {
    if (!assistantRequest.current) return;
    assistantRequest.current.abort();
    assistantRequest.current = null;
    setVoicePhase((phase) => phase === 'thinking' ? 'idle' : phase);
  }, []);
  useLayoutEffect(() => {
    cancelAssistantRequest();
  }, [cancelAssistantRequest, screen, menuView, cart, dining, checkout, checkoutState, confirmHome, selectedItem, optionDraft]);

  const cancelHome = () => {
    setConfirmHome(false);
    voiceReply('담은 메뉴를 그대로 두었어요. 계속 주문해 주세요.', true);
  };
  const resetVoice = () => {
    cancelAssistantRequest();
    orderHistory.current = [];
    stopAutomaticSession();
    setHeard('');
    setVoiceMessage('');
    setVoiceDraft(null);
    setAssistantPending(null);
    setAfterVoiceAdd(false);
    setChooseVoiceDining(false);
  };
  const resetAndGoHome = () => {
    resetVoice();
    cancelSpeech();
    setCart([]);
    setDining(null);
    setConfirmHome(false);
    setCheckout(false);
    setCheckoutState(EMPTY_CHECKOUT);
    setSelectedItem(null);
    setOptionDraft(EMPTY_OPTIONS);
    setHighlightedLine(null);
    setMenuView({ category: '전체' });
    setScreen('home');
  };
  const requestHome = () => {
    if (!cart.length) {
      resetAndGoHome();
      return;
    }
    setSelectedItem(null);
    setCheckout(false);
    setConfirmHome(true);
    voiceReply('담은 메뉴를 지우고 처음으로 갈까요?', true);
  };
  const openCheckout = ({ chosenDining = dining }: { chosenDining?: Dining | null } = {}) => {
    setSelectedItem(null);
    setScreen('menu');
    setVoiceDraft(null);
    setAssistantPending(null);
    setAfterVoiceAdd(false);
    setChooseVoiceDining(false);
    setCheckout(true);
    setCheckoutState(EMPTY_CHECKOUT);
    voiceReply(checkoutGuide('review', chosenDining), true);
  };
  const closeCheckout = () => {
    setCheckout(false);
    voiceReply('메뉴판으로 돌아왔어요. 더 담으실 메뉴를 골라 주세요.', true);
  };
  const selectDining = (mode: Dining) => {
    setDining(mode);
    if (chooseVoiceDining && cart.length) {
      openCheckout({ chosenDining: mode });
      return;
    }
    setHeard('');
    setScreen('menu');
    if (microphoneEnabled && recognitionSupported) {
      automaticSession.current = true;
      voiceReply('드시고 싶은 메뉴를 골라 주세요.', true);
    } else {
      setVoiceMessage('드시고 싶은 메뉴를 골라 주세요.');
    }
  };
  const chooseCheckoutDining = (mode: Dining | null) => {
    setDining(mode);
    voiceReply(mode ? '이용 방법을 골랐어요. 주문 내역을 확인하고 다음을 눌러 주세요.' : '매장에서 드실지, 포장하실지 골라 주세요.', true);
  };
  const voiceReply = (message: string, waitForAnswer = false) => {
    orderHistory.current = [...orderHistory.current, { role: 'assistant' as const, text: message.slice(0, 500) }].slice(-8);
    setVoiceMessage(message);
    if (waitForAnswer && automaticSession.current && microphoneEnabled) {
      silenceRetries.current = 0;
      setVoicePhase('speaking');
      speak(message, () => {
        if (!automaticSession.current) return;
        if (recognitionSupported) setVoicePhase('queued');
        else stopAutomaticSession();
      });
      return;
    }
    speak(message);
  };
  const showCategory = (category: string, say = false) => {
    if (!say) setHeard('');
    setSelectedItem(null);
    setCheckout(false);
    setScreen('menu');
    setMenuView({ category });
    const label = category === '신상품' ? '신메뉴' : category === '전체' ? '전체 메뉴' : category + ' 메뉴';
    const message = label + '를 보여드릴게요.';
    if (say || automaticSession.current) voiceReply(message, true);
    else setVoiceMessage(message);
  };

  const chooseItem = (item: MenuItem) => {
    setHeard('');
    setSelectedItem(item);
    setOptionDraft(EMPTY_OPTIONS);
    setVoiceDraft(null);
    setAssistantPending(null);
    voiceReply(item.option_groups?.length ? '옵션과 수량을 고르고 주문 목록에 담아 주세요.' : '수량을 고르고 주문 목록에 담아 주세요.', true);
  };
  const putInCart = (item: MenuItem, count: number, options: SelectedOption[] = []) => {
    const sortedOptions = [...options].sort((a, b) => a.choice_id.localeCompare(b.choice_id));
    const lineId = cartLineId(item, sortedOptions);
    const quantityInCart = cart.find((entry) => entry.lineId === lineId)?.quantity ?? 0;
    const added = Math.min(count, 99 - quantityInCart);
    if (added <= 0) {
      voiceReply('같은 메뉴는 주문 목록에 아흔아홉 개까지 담을 수 있어요.', true);
      return;
    }
    setCart((current) => addCartItem(current, item, added, sortedOptions));
    setAssistantPending(null);
    setSelectedItem(null);
    setHighlightedLine(lineId);
    setAfterVoiceAdd(true);
    setChooseVoiceDining(false);
    const name = item.temperature === 'ICE' ? '아이스 ' + item.name : item.name;
    const unit = item.group === '푸드' ? '개' : '잔';
    voiceReply(name + ' ' + added + unit + ' 담았어요. 더 필요한 거 있으세요?', true);
  };
  const orderByVoice = (transcript: string, fromTouch = false) => {
    if (!fromTouch) setHeard(transcript);
    const normalized = transcript.replace(/[\s.!?。？！]/g, '');
    if (confirmHome) {
      if (/^(?:네|예|응|지워줘|지워주세요|지우고처음으로|취소할게요|처음으로가주세요)$/.test(normalized)) resetAndGoHome();
      else if (/^(?:아니요|아뇨|아니|계속주문|계속주문할게요)$/.test(normalized)) cancelHome();
      else voiceReply('주문을 지우려면 네, 계속하려면 아니요라고 말씀해 주세요.', true);
      return;
    }
    if (/^(?:주문안할게요|주문안할래요|주문안할래|안살게요|주문취소|주문취소해줘|주문취소해주세요|처음으로|처음으로가줘|처음으로돌아가줘)$/.test(normalized)) {
      requestHome();
      return;
    }
    const requestedCategory = categoryFromSpeech(transcript, items);
    if (requestedCategory) {
      showCategory(requestedCategory, true);
      return;
    }
    const requestedDining = /^(?:포장|포장이요|포장으로|포장해주세요|포장할게요|가져갈게요|가지고갈게요)$/.test(normalized)
      ? '포장'
      : /^(?:매장|매장이요|매장에서|매장에서먹을게요|매장에서먹고갈게요|먹고갈게요|여기서먹을게요)$/.test(normalized)
        ? '매장 이용'
        : null;
    if (requestedDining && chooseVoiceDining && cart.length) {
      selectDining(requestedDining);
      return;
    }
    const orderComplete = /^(?:아니요|아뇨|없어요|더\s*없어요|이게\s*다예요|결제\s*(?:할게요|해\s*주세요))[.!?]*$/;
    if (afterVoiceAdd && cart.length && orderComplete.test(transcript)) {
      setAfterVoiceAdd(false);
      if (dining) {
        openCheckout();
      } else {
        setChooseVoiceDining(true);
        voiceReply('매장에서 드세요, 아니면 포장이세요?', true);
      }
      return;
    }
    if (checkout) {
      if (requestedDining) {
        chooseCheckoutDining(requestedDining);
      } else {
        voiceReply('화면의 선택을 이어가거나, 메뉴를 다시 보여 달라고 말씀해 주세요.', true);
      }
      return;
    }
    if (loadState !== 'ready') {
      voiceReply('메뉴를 아직 불러오지 못했어요. 메뉴 화면에서 다시 시도해 주세요.');
      return;
    }
    const result = interpretVoiceOrder(transcript, items, voiceDraft);
    setVoiceDraft(result.draft ?? null);
    if (!result.item) {
      if (result.draft) {
        setScreen('menu');
        setSelectedItem(null);
        setAfterVoiceAdd(false);
        if (result.draft.waitingFor === 'temperature') {
          const matched = items.find((item) => item.name === result.draft?.displayName);
          const category = matched?.categories.find((name) => name !== '신상품');
          if (category && menuView.category !== category) setMenuView({ category });
        }
      }
      voiceReply(result.message, true);
      return;
    }
    setScreen('menu');
    putInCart(result.item, result.count);
  };

  const currentKioskState = (): KioskState => ({ screen, menuView, selectedItem, optionDraft, highlightedLine, cart, dining, checkout,
    checkoutState, confirmHome, voiceDraft, pending: assistantPending, afterVoiceAdd, largeText });

  const applyKioskDecision = (decision: OrderDecision, state: KioskState) => {
    const { next, message } = prepareOrderDecision({ decision, state, items });
    if (next.resetOrder) {
      resetAndGoHome();
      return;
    }
    setScreen(next.screen);
    setMenuView(next.menuView);
    setSelectedItem(next.selectedItem);
    setOptionDraft(next.optionDraft);
    setHighlightedLine(next.highlightedLine);
    setCart(next.cart);
    setDining(next.dining);
    setCheckout(next.checkout);
    setCheckoutState(next.checkoutState);
    setConfirmHome(next.confirmHome);
    setVoiceDraft(next.voiceDraft);
    setAssistantPending(next.pending);
    setAfterVoiceAdd(next.afterVoiceAdd);
    if (next.largeText !== state.largeText) setLargeText(next.largeText);
    if (next.cart !== state.cart || next.checkout) setChooseVoiceDining(false);
    setVoicePhase('idle');
    voiceReply(message, true);
  };

  const pressScreenControl = (control_id: ScreenControl) => {
    cancelAssistantRequest();
    setHeard('');
    applyKioskDecision({ actions: [{ type:'press_control', control_id }] }, currentKioskState());
  };

  const finishPayment = () => finish(resetAndGoHome);
  const submitPayment = () => submit({
    cart, dining,
    onStart: () => {
      stopAutomaticSession();
      cancelAssistantRequest();
      cancelRecognition();
    },
    onComplete: voiceReply,
    onFinish: resetAndGoHome,
  });

  async function handleAssistantTurn(input: string) {
    const transcript = input.trim().slice(0, 500);
    if (!transcript || assistantRequest.current || paymentBusy.current || receipt) return;
    if (loadState !== 'ready') {
      orderByVoice(transcript);
      return;
    }
    const state = currentKioskState();
    const turn = makeOrderTurn({ transcript, items, history: orderHistory.current, state });
    orderHistory.current = [...orderHistory.current, { role: 'customer' as const, text: transcript }].slice(-8);
    setHeard(transcript);
    const controller = new AbortController();
    assistantRequest.current = controller;
    setVoicePhase('thinking');
    const timeout = setTimeout(() => controller.abort(), 23000);
    try {
      const result = await getOrderDecision(turn, controller.signal);
      if (assistantRequest.current !== controller) return;
      if (result.mode === 'rules') {
        setVoicePhase('idle');
        orderByVoice(transcript);
        return;
      }
      applyKioskDecision(result, state);
    } catch {
      if (assistantRequest.current !== controller) return;
      setVoicePhase('idle');
      voiceReply('주문 내용을 처리하지 못했어요. 다시 말씀하시거나 화면에서 골라 주세요.', true);
    } finally {
      clearTimeout(timeout);
      if (assistantRequest.current === controller) assistantRequest.current = null;
    }
  }

  const startAutomaticGreeting = useEffectEvent(() => {
    setGreetingPending(false);
    if (automaticSession.current) return;
    setHeard('');
    automaticSession.current = microphoneEnabled && Boolean(recognitionSupported);
    voiceReply(VOICE_GREETING, true);
  });
  const detectNewCustomer = useEffectEvent(() => {
    customerPresent.current = true;
    if (screen === 'home' || leftDuringCheckout.current) setGreetingPending(true);
  });
  const finishApproachSession = useEffectEvent(() => {
    customerPresent.current = false;
    setGreetingPending(false);
    if (paymentBusy.current) leftDuringCheckout.current = true;
    else finishPayment();
  });
  useEffect(() => {
    if (!cameraEnabled) return;
    return observeApproach({
      onApproach: detectNewCustomer,
      onDeparture: finishApproachSession,
      onUnavailable: () => {
        customerPresent.current = false;
        setGreetingPending(false);
        setCameraEnabled(false);
        setVoiceMessage('접근 감지를 사용할 수 없어요. 화면에서 주문을 시작해 주세요.');
      },
    });
  }, [cameraEnabled]);
  useEffect(() => {
    if (greetingPending && screen === 'home' && !checkout && !receipt && !confirmHome && !cart.length && loadState === 'ready') {
      startAutomaticGreeting();
    }
  }, [greetingPending, screen, loadState, checkout, receipt, confirmHome, cart.length]);
  const adjustCartQuantity = (lineId: string, delta: number) => {
    cancelAssistantRequest();
    cancelRecognition();
    const { screens, maximum } = CART_QUANTITY_BUTTONS;
    const { minimum } = checkout ? screens.review : screens.menu;
    setCart((current) => current.flatMap((item) => {
      if ((item.lineId || item.id) !== lineId) return [item];
      const quantity = Math.max(minimum, Math.min(maximum, item.quantity + delta));
      return quantity > 0 ? [{ ...item, quantity }] : [];
    }));
    if (automaticSession.current) setVoicePhase('queued');
  };
  const clearCart = () => {
    if (screen === 'menu') {
      const resumeVoice = automaticSession.current || customerPresent.current;
      resetVoice();
      automaticSession.current = microphoneEnabled && resumeVoice;
      pressScreenControl('clear_cart');
      return;
    }
    setCart([]);
    setHighlightedLine(null);
    resetVoice();
    voiceReply('주문 목록을 비웠어요. 원하시는 메뉴를 골라 주세요.');
  };
  const toggleCamera = () => {
    customerPresent.current = false;
    setGreetingPending(false);
    setVoiceMessage('');
    setCameraEnabled((active) => !active);
  };
  const microphoneOn = Boolean(recognitionSupported && microphoneEnabled);
  const microphoneToggle = <Button type="button" className="control-button microphone-toggle" role="switch"
    aria-label="음성 주문 마이크" aria-checked={microphoneOn} disabled={!recognitionSupported} onClick={() => toggleMicrophone(Boolean(assistantRequest.current))}>
    <Icon name="mic" size={20}/><span>마이크 {microphoneOn ? '켜짐' : '꺼짐'}</span>
  </Button>;
  const voiceIndicator = VOICE_INDICATORS[voicePhase];
  const voiceStatus = voiceIndicator || voiceMessage || (!recognitionSupported ? '이 브라우저에서는 화면을 눌러 주문해 주세요.' : '');
  const voiceFeedback = (voiceStatus || heard) && <div className="voice-feedback" role="status">
    {heard && <p className="voice-heard">들었어요: {heard}</p>}
    {voiceStatus && voiceStatus !== VOICE_GREETING && <p>{voiceStatus}</p>}
  </div>;
  const assistantChoices = assistantPending && assistantPending.choices.length > 0 && !confirmHome && <div className="order-guide-choices">
      {assistantPending.choices.map((choice) => <Button type="button" key={choice}
        disabled={voicePhase === 'thinking'} onClick={() => { cancelRecognition(); void handleAssistantTurn(choice); }}>{choice}</Button>)}
  </div>;
  const guide = <OrderGuide message={voiceMessage || '드시고 싶은 메뉴를 골라 주세요.'} heard={heard}
    indicator={voiceIndicator}>
    {assistantChoices}
    {voiceDraft?.waitingFor === 'temperature' && !selectedItem && !checkout && !confirmHome && <>
      <p className="order-guide-pending">{voiceDraft.displayName}{voiceDraft.count ? ' ' + voiceDraft.count + '잔' : ''} · 온도 선택</p>
      <div className="order-guide-choices">
        <Button type="button" onClick={() => orderByVoice('아이스로', true)}>아이스</Button>
        <Button type="button" onClick={() => orderByVoice('따뜻하게', true)}>따뜻하게</Button>
      </div>
    </>}
    {voiceDraft?.waitingFor === 'quantity' && !selectedItem && !checkout && !confirmHome && <>
      <p className="order-guide-pending">{voiceDraft.displayName} · 수량 선택</p>
      <div className="order-guide-choices">{[1, 2, 3].map((count) =>
        <Button type="button" key={count} onClick={() => orderByVoice(count + '개', true)}>{count}개</Button>)}</div>
    </>}
    {chooseVoiceDining && !checkout && !confirmHome && <div className="order-guide-choices">
      <Button type="button" onClick={() => selectDining('매장 이용')}>매장에서 먹기</Button>
      <Button type="button" onClick={() => selectDining('포장')}>포장하기</Button>
    </div>}
  </OrderGuide>;

  return <div className={`kiosk-shell${screen === 'home' ? ' is-home' : ''}${largeText ? ' large-text' : ''}`}>
    {screen === 'home' ? <HomeScreen largeText={largeText} setLargeText={setLargeText} slow={slow} setSlow={setSlow}
      cameraEnabled={cameraEnabled} toggleCamera={toggleCamera} microphoneToggle={microphoneToggle}
      voiceFeedback={voiceFeedback} assistantChoices={assistantChoices} selectDining={selectDining}
      cart={cart} clearCart={clearCart} adjustCartQuantity={adjustCartQuantity} openCheckout={openCheckout}/> : <MenuKiosk items={items} loadState={loadState} onRetry={retry}
      cart={cart} onQuantityChange={adjustCartQuantity} speak={speak} onHome={() => pressScreenControl('start_home')}
      onCheckout={() => pressScreenControl('review_order')}
      largeText={largeText} setLargeText={setLargeText} slow={slow} setSlow={setSlow}
      speaking={speaking} stopSpeech={stopSpeech} microphoneToggle={microphoneToggle} guide={checkout || confirmHome ? null : guide}
      menuView={menuView} onCategory={showCategory} selectedItem={selectedItem} onSelectItem={chooseItem}
      onCloseItem={() => pressScreenControl('cancel_options')} onAddItem={putInCart} highlightedLine={highlightedLine}
      onClear={clearCart} optionDraft={optionDraft} setOptionDraft={setOptionDraft}/>}
    {confirmHome && <ResetOrderDialog onCancel={() => pressScreenControl('keep_order')} onConfirm={() => pressScreenControl('reset_order')} guide={guide}/>}
    <div className="speech-status" role="status">{audioStatus}</div>
    {(checkout || receipt) && <CheckoutFlow cart={cart} dining={dining} checkoutState={checkoutState} setCheckoutState={setCheckoutState} onDiningChange={chooseCheckoutDining}
      onQuantityChange={adjustCartQuantity} onClose={closeCheckout} onControl={pressScreenControl} onPay={submitPayment} onFinish={finishPayment}
      receipt={receipt} submitting={submitting} paymentError={paymentError} guide={guide}/>}
  </div>;
}
