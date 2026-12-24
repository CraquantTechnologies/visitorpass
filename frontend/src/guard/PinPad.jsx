import { useId } from 'react';

import { useLanguage } from '../i18n/context.js';

export const PIN_LENGTH = 6;
const DIGITS = ['1', '2', '3', '4', '5', '6', '7', '8', '9'];

/**
 * PIN entry on large keys, shown as dots. There is deliberately no input element: the browser
 * then has nothing to autofill or offer to save. A physical keyboard works when focus is inside.
 */
export default function PinPad({ label, value, onChange, disabled }) {
  const { t } = useLanguage();
  const labelId = useId();

  const add = (digit) => {
    if (!disabled && value.length < PIN_LENGTH) onChange(value + digit);
  };
  const remove = () => {
    if (!disabled) onChange(value.slice(0, -1));
  };

  function onKeyDown(event) {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (/^[0-9]$/.test(event.key)) add(event.key);
    else if (event.key === 'Backspace') remove();
    else return;
    event.preventDefault();
  }

  const key = (digit) => (
    <button key={digit} type="button" disabled={disabled} onClick={() => add(digit)}>
      {digit}
    </button>
  );

  return (
    <div
      role="group"
      aria-labelledby={labelId}
      tabIndex={0}
      className="pin-pad"
      onKeyDown={onKeyDown}
    >
      <p id={labelId} className="label">
        {label}
      </p>
      <div className="dots" aria-hidden="true">
        {Array.from({ length: PIN_LENGTH }, (_, i) => (
          <span key={i} className={i < value.length ? 'dot filled' : 'dot'} />
        ))}
      </div>
      <p role="status" className="visually-hidden">
        {t('pin.entered', { count: value.length, total: PIN_LENGTH })}
      </p>
      <div className="keys">
        {DIGITS.map(key)}
        <button type="button" className="word" disabled={disabled} onClick={() => onChange('')}>
          {t('pin.clear')}
        </button>
        {key('0')}
        <button type="button" className="word" disabled={disabled} onClick={remove}>
          {t('pin.delete')}
        </button>
      </div>
    </div>
  );
}
