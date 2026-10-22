import { useEffect } from 'react';

// While a text field has focus the on-screen keyboard is open; the tab bar is
// hidden then so it does not float over the keyboard or make the page jump.
export function useKeyboardOpen() {
  useEffect(() => {
    const isField = (el) => el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName);
    const onIn = (e) => isField(e.target) && document.body.classList.add('kb-open');
    const onOut = () => document.body.classList.remove('kb-open');
    document.addEventListener('focusin', onIn);
    document.addEventListener('focusout', onOut);
    return () => {
      document.removeEventListener('focusin', onIn);
      document.removeEventListener('focusout', onOut);
      onOut();
    };
  }, []);
}
