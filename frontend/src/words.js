// Confirmation words are compared without case, without surrounding spaces, and
// with ё = е, so nobody is blocked by a keyboard layout or a habit.
export const normalizeWord = (s) => (s || '').trim().toLowerCase().replace(/ё/g, 'е');
export const sameWord = (typed, word) => normalizeWord(typed) === normalizeWord(word);
