// matchMedia that also works where it is missing (tests, very old browsers).
export function media(query) {
  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    return window.matchMedia(query);
  }
  return { matches: false, addEventListener() {}, removeEventListener() {} };
}

export const REDUCED_MOTION = '(prefers-reduced-motion: reduce)';
