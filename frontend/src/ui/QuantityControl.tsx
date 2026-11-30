import type { ReactNode } from 'react';
import Button from './Button';

type Props = {
  className: string;
  buttonClassName?: string;
  label?: string;
  decreaseLabel: string;
  increaseLabel: string;
  decrease?: string;
  increase?: string;
  canDecrease?: boolean;
  canIncrease?: boolean;
  onChange: (delta: -1 | 1) => void;
  children: ReactNode;
};

export default function QuantityControl({
  className, buttonClassName, label, decreaseLabel, increaseLabel, decrease = '−', increase = '＋',
  canDecrease = true, canIncrease = true, onChange, children,
}: Props) {
  return <div className={className} role={label ? 'group' : undefined} aria-label={label}>
    <Button className={buttonClassName} aria-label={decreaseLabel} disabled={!canDecrease} onClick={() => onChange(-1)}>{decrease}</Button>
    {children}
    <Button className={buttonClassName} aria-label={increaseLabel} disabled={!canIncrease} onClick={() => onChange(1)}>{increase}</Button>
  </div>;
}
