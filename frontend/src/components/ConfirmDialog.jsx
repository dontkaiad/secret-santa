import { useEffect, useRef } from 'react';

// A small modal question. Focus starts on the safe choice, Escape cancels.
export default function ConfirmDialog({ title, text, confirmLabel, cancelLabel, onConfirm, onCancel }) {
  const cancelRef = useRef(null);
  useEffect(() => {
    cancelRef.current && cancelRef.current.focus();
    const onKey = (e) => e.key === 'Escape' && onCancel();
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onCancel]);
  return (
    <div className="scrim" role="presentation">
      <div className="dialog panel" role="dialog" aria-modal="true" aria-labelledby="dialog-title">
        <h2 id="dialog-title" className="display section-title">{title}</h2>
        <div className="dialog-text">{text}</div>
        <div className="actions">
          <button ref={cancelRef} type="button" className="btn" onClick={onCancel}>{cancelLabel}</button>
          <button type="button" className="btn ghost" onClick={onConfirm}>{confirmLabel}</button>
        </div>
      </div>
    </div>
  );
}
