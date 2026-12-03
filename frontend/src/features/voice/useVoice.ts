import { useCallback, useEffect, useEffectEvent, useLayoutEffect, useRef, useState } from 'react';
import { preferredKoreanVoice } from '../order/voiceOrder.js';
import type { BrowserRecognition, VoicePhase } from './types';

const LISTEN_WINDOW_MS = 8500;

type Input = {
  slow: boolean;
  canStart: () => boolean;
  onTranscript: (transcript: string) => void | Promise<void>;
};

export function useVoice({ slow, canStart, onTranscript }: Input) {
  const [speaking, setSpeaking] = useState(false);
  const [audioStatus, setAudioStatus] = useState('');
  const [voicePhase, setVoicePhase] = useState<VoicePhase>('idle');
  const [heard, setHeard] = useState('');
  const [voiceMessage, setVoiceMessage] = useState('');
  const speechRef = useRef<SpeechSynthesisUtterance | null>(null);
  const recognitionRef = useRef<BrowserRecognition | null>(null);
  const recognitionTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const automaticSession = useRef(false);
  const silenceRetries = useRef(0);
  const customerPresent = useRef(false);
  const transcriptHandler = useRef(onTranscript);
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;

  useLayoutEffect(() => { transcriptHandler.current = onTranscript; });

  const cancelRecognition = useCallback(() => {
    const active = recognitionRef.current;
    recognitionRef.current = null;
    clearTimeout(recognitionTimer.current);
    if (active) active.abort();
    setVoicePhase('idle');
  }, []);
  const cancelSpeech = useCallback(() => {
    speechRef.current = null;
    window.speechSynthesis?.cancel();
    setSpeaking(false);
    setAudioStatus('');
  }, []);
  const stopAutomaticSession = () => {
    if (automaticSession.current) cancelSpeech();
    automaticSession.current = false;
    cancelRecognition();
  };
  const speak = useCallback((message: string, afterSpeech?: (played: boolean) => void) => {
    if (recognitionRef.current) cancelRecognition();
    if (automaticSession.current) setVoicePhase('speaking');
    const finishSpeech = (played: boolean) => {
      if (afterSpeech) afterSpeech(played);
      else if (automaticSession.current) setVoicePhase('queued');
    };
    if (!('speechSynthesis' in window) || !('SpeechSynthesisUtterance' in window)) {
      finishSpeech(false);
      return;
    }
    cancelSpeech();
    const utterance = new SpeechSynthesisUtterance(message);
    utterance.lang = 'ko-KR'; utterance.rate = slow ? 0.75 : 0.96;
    utterance.pitch = 1.08;
    const voice = preferredKoreanVoice(window.speechSynthesis.getVoices());
    if (voice) utterance.voice = voice;
    speechRef.current = utterance;
    utterance.onstart = () => {
      if (speechRef.current !== utterance) return;
      setSpeaking(true);
      if (!afterSpeech) setAudioStatus('음성 안내를 재생하고 있어요.');
    };
    utterance.onend = () => {
      if (speechRef.current !== utterance) return;
      speechRef.current = null;
      setSpeaking(false);
      setAudioStatus('');
      finishSpeech(true);
    };
    utterance.onerror = (event) => {
      if (speechRef.current !== utterance) return;
      speechRef.current = null;
      setSpeaking(false);
      if (!afterSpeech && !['interrupted', 'canceled'].includes(event.error)) {
        setAudioStatus('음성 재생이 안 돼요. 화면의 글자를 확인해 주세요.');
      }
      finishSpeech(false);
    };
    window.speechSynthesis.speak(utterance);
  }, [cancelRecognition, cancelSpeech, slow]);
  const startRecognition = () => {
    if (recognitionRef.current || !canStart() || !Recognition) return;
    cancelSpeech();
    setVoicePhase('starting');
    const recognition = new Recognition();
    recognition.lang = 'ko-KR';
    recognition.continuous = false;
    recognition.interimResults = false;
    recognitionRef.current = recognition;
    const retryAfterSilence = () => {
      if (!automaticSession.current || (!customerPresent.current && silenceRetries.current >= 1)) return false;
      silenceRetries.current += 1;
      setVoicePhase('queued');
      return true;
    };
    recognition.onstart = () => {
      if (recognitionRef.current !== recognition) return;
      setVoicePhase('listening');
      if (automaticSession.current) {
        recognitionTimer.current = setTimeout(() => {
          if (recognitionRef.current === recognition) recognition.stop();
        }, LISTEN_WINDOW_MS);
      }
    };
    recognition.onresult = (event) => {
      if (recognitionRef.current !== recognition) return;
      const result = event.results[event.resultIndex];
      const transcript = result?.isFinal ? result[0]?.transcript.trim() : '';
      if (!transcript) return;
      cancelRecognition();
      void transcriptHandler.current(transcript);
    };
    recognition.onerror = (event) => {
      if (recognitionRef.current !== recognition) return;
      recognitionRef.current = null;
      clearTimeout(recognitionTimer.current);
      if (event.error === 'no-speech' && retryAfterSilence()) return;
      const wasAutomatic = automaticSession.current;
      automaticSession.current = false;
      setVoicePhase('idle');
      const errors: Record<string, string> = {
        'not-allowed': '',
        'service-not-allowed': '음성 인식을 사용할 수 없어요. 화면을 눌러 주문해 주세요.',
        'audio-capture': '마이크를 찾지 못했어요. 화면을 눌러 주문해 주세요.',
        network: '음성 연결이 끊겼어요. 다시 시도하거나 화면을 눌러 주세요.',
        'no-speech': wasAutomatic ? '아래 버튼을 눌러 주문을 이어갈 수 있어요.' : '말소리를 듣지 못했어요. 다시 말씀해 주세요.',
      };
      setVoiceMessage(errors[event.error] ?? '음성을 인식하지 못했어요. 다시 시도해 주세요.');
    };
    recognition.onend = () => {
      if (recognitionRef.current !== recognition) return;
      recognitionRef.current = null;
      clearTimeout(recognitionTimer.current);
      if (retryAfterSilence()) return;
      setVoicePhase('idle');
      setVoiceMessage(automaticSession.current ? '말소리를 듣지 못했어요. 화면을 눌러 주문을 이어가 주세요.' : '말소리를 듣지 못했어요. 다시 말씀해 주세요.');
      automaticSession.current = false;
    };
    try {
      recognition.start();
    } catch {
      stopAutomaticSession();
      setVoiceMessage('마이크를 시작할 수 없어요. 화면을 눌러 주문해 주세요.');
    }
  };

  const listenAfterReply = useEffectEvent(() => {
    if (automaticSession.current) startRecognition();
  });
  useEffect(() => {
    if (voicePhase === 'queued') listenAfterReply();
  }, [voicePhase]);
  useEffect(() => {
    window.speechSynthesis?.getVoices();
    return () => {
      clearTimeout(recognitionTimer.current);
      const active = recognitionRef.current;
      recognitionRef.current = null;
      active?.abort();
      speechRef.current = null;
      window.speechSynthesis?.cancel();
    };
  }, []);

  const stopSpeech = () => {
    cancelSpeech();
    if (automaticSession.current && !recognitionRef.current) setVoicePhase('queued');
    setAudioStatus('음성 안내를 멈췄어요.');
  };

  return { speaking, audioStatus, voicePhase, setVoicePhase, heard, setHeard, voiceMessage, setVoiceMessage,
    recognitionSupported: Boolean(Recognition), automaticSession,
    silenceRetries, customerPresent, cancelRecognition, cancelSpeech, stopAutomaticSession, speak, stopSpeech };
}
