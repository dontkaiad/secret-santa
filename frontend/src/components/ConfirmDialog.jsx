import { useEffect, useRef } from 'react';

// A small modal question. Focus starts on the safe choice, Escape cancels.
// `children` (optional) sits between the text and the buttons, e.g. an input.
export default function ConfirmDialog({ title, text, children, confirmLabel, cancelLabel, onConfirm, onCancel }) {
  const cancelRef = useRef(null);
  // Focus moves once, when the dialog opens. It must not depend on onCancel: that is a new function
  // on every render of the parent, and a field inside the dialog re-renders the parent per keystroke.
  useEffect(() => { cancelRef.current && cancelRef.current.focus(); }, []);
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onCancel();
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onCancel]);
  return (
    <div className="scrim" role="presentation">
      <div className="dialog panel" role="dialog" aria-modal="true" aria-labelledby="dialog-title">
        <h2 id="dialog-title" className="display section-title">{title}</h2>
        <div className="dialog-text">{text}</div>
        {children}
        <div className="actions">
          <button ref={cancelRef} type="button" className="btn" onClick={onCancel}>{cancelLabel}</button>
          <button type="button" className="btn ghost" onClick={onConfirm}>{confirmLabel}</button>
        </div>
      </div>
    </div>
  );
}
