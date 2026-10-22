import { useEffect, useRef, useState } from 'react';
import { sameWord } from '../words.js';

// A modal that only unlocks its action once the person has typed a given word.
export default function TypedConfirmDialog({ title, text, word, confirmLabel, cancelLabel, onConfirm, onCancel }) {
  const [typed, setTyped] = useState('');
  const input = useRef(null);
  const ok = sameWord(typed, word);
  useEffect(() => {
    input.current && input.current.focus();
    const onKey = (e) => e.key === 'Escape' && onCancel();
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onCancel]);
  return (
    <div className="scrim" role="presentation">
      <form
        className="dialog panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="typed-title"
        onSubmit={(e) => { e.preventDefault(); if (ok) onConfirm(); }}
      >
        <h2 id="typed-title" className="display section-title">{title}</h2>
        <p>{text}</p>
        <div className="field">
          <label htmlFor="typed-word">{`Введи слово «${word}»`}</label>
          <input id="typed-word" ref={input} className="input" type="text" value={typed}
            autoComplete="off" autoCapitalize="off" onChange={(e) => setTyped(e.target.value)} />
        </div>
        <div className="actions">
          <button type="button" className="btn" onClick={onCancel}>{cancelLabel}</button>
          <button type="submit" className="btn ghost" disabled={!ok}>{confirmLabel}</button>
        </div>
      </form>
    </div>
  );
}
