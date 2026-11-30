import type { ReactNode } from 'react';

export function Icon({ name, size = 24 }: { name: 'cup' | 'volume' | 'mic' | 'arrow' | 'store' | 'bag'; size?: number }) {
  const paths = {
    cup: <><path d="M4 8h13v6a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5V8ZM17 9h1.5a2.5 2.5 0 0 1 0 5H17M3 21h16M8 3v2M12 3v2"/></>,
    volume: <><path d="M4 9v6h4l5 4V5L8 9H4Z"/><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11"/></>,
    mic: <><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6"/></>,
    arrow: <path d="M5 12h14M14 7l5 5-5 5"/>,
    store: <><path d="M3 10h18l-2-6H5l-2 6ZM5 10v10h14V10M9 20v-6h6v6"/><path d="M3 10c0 2 3 3 4.5 1 1.5 2 3 2 4.5 0 1.5 2 3 2 4.5 0 1.5 2 4.5 1 4.5-1"/></>,
    bag: <><path d="M5 8h14l1 12H4L5 8ZM9 9V6a3 3 0 0 1 6 0v3"/></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

export function Mascot() {
  return <svg className="caife-mascot" viewBox="0 0 220 220" role="img" aria-label="웃고 있는 카이페 커피잔 캐릭터">
    <ellipse cx="110" cy="198" rx="72" ry="10" fill="#CDBFAF" opacity=".35"/>
    <path d="M57 76C61 58 77 47 98 47h28c22 0 36 11 40 29l-9 75c-3 20-18 32-37 32H99c-19 0-34-12-37-32Z" fill="#FFE7BD" stroke="#594031" strokeWidth="5"/>
    <path d="M165 88h8c14 0 20 9 18 20-1 13-11 20-26 20" fill="none" stroke="#594031" strokeWidth="7" strokeLinecap="round"/>
    <path d="M54 77h115c3 0 5-3 5-6v-7c0-4-3-7-7-7H57c-4 0-7 3-7 7v7c0 3 2 6 4 6Z" fill="#BC7E5A" stroke="#594031" strokeWidth="5"/>
    <path d="M78 112c0-4 3-7 6-7s6 3 6 7-3 7-6 7-6-3-6-7Zm54 0c0-4 3-7 6-7s6 3 6 7-3 7-6 7-6-3-6-7Z" fill="#594031"/>
    <path d="M101 127q10 10 20 0" fill="none" stroke="#594031" strokeWidth="4" strokeLinecap="round"/>
    <ellipse cx="69" cy="125" rx="8" ry="4" fill="#EBAA98" opacity=".7"/><ellipse cx="153" cy="125" rx="8" ry="4" fill="#EBAA98" opacity=".7"/>
    <path d="M81 182l-5 12M141 182l5 12M63 137l-11 8M158 137l11 8" stroke="#594031" strokeWidth="7" strokeLinecap="round"/>
    <path d="M95 39c-7-6 3-10 0-16M120 39c-7-6 3-10 0-16" fill="none" stroke="#B78462" strokeWidth="4" strokeLinecap="round"/>
  </svg>;
}


export function OrderGuide({ message, heard, indicator, children }: { message: string; heard: string; indicator?: string; children: ReactNode }) {
  return <aside className="order-guide" aria-label="카이페 안내">
    <div className="order-guide-avatar" aria-hidden="true"><Mascot/></div>
    <div className="order-guide-copy">
      <div className="order-guide-meta"><strong>CAIFE 안내</strong>{indicator && <span role="status">{indicator}</span>}</div>
      {heard && <p className="order-guide-heard">들었어요 · {heard}</p>}
      <p className="order-guide-message" role="status">{message}</p>
      {children}
    </div>
  </aside>;
}
