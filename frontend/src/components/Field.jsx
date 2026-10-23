import { useId } from 'react';
import { TEXT } from '../text.js';

// One labelled text field. Length limits come from the server, so what the form
// allows is exactly what the server accepts. Counter shown for long fields.
export default function Field({
  label, value, onChange, limit, multiline = false, readOnly = false, counter = false,
  placeholder, autoComplete, inputMode, className = '', autoFocus = false,
}) {
  const id = useId();
  const Tag = multiline ? 'textarea' : 'input';
  const near = limit && value.length >= limit * 0.9;
  return (
    <div className={`field ${className}`}>
      <label htmlFor={id}>{label}</label>
      <Tag
        id={id}
        className="input"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        maxLength={limit}
        readOnly={readOnly}
        autoFocus={autoFocus}
        placeholder={placeholder}
        autoComplete={autoComplete}
        inputMode={inputMode}
        rows={multiline ? 3 : undefined}
        {...(multiline ? {} : { type: 'text' })}
      />
      {counter && limit ? (
        <span className={near ? 'counter warn' : 'counter'} aria-hidden="true">
          {TEXT.card.counter(value.length, limit)}
        </span>
      ) : null}
    </div>
  );
}
