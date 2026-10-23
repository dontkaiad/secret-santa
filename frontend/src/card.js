// Card helpers shared by the screen and its tests.
export const FIELD_KEYS = [
  'name', 'likes', 'dislikes',
  'addr_fio', 'addr_country', 'addr_city', 'addr_zip', 'addr_line', 'addr_phone',
];
export const ADDRESS_KEYS = FIELD_KEYS.slice(3);

export function pickCard(card) {
  return Object.fromEntries(FIELD_KEYS.map((k) => [k, card[k] ?? '']));
}

// Only the fields of `keys` (default: all) that differ from what the server has.
export function changedFields(values, saved, keys = FIELD_KEYS) {
  return Object.fromEntries(keys.filter((k) => values[k] !== saved[k]).map((k) => [k, values[k]]));
}

// Mirrors the server's rule for a "ready" card (the server stays the authority):
// at least one of likes/dislikes and every address field.
export function missingParts(values, labels, likesOrDislikesLabel) {
  const filled = (k) => (values[k] || '').trim() !== '';
  const missing = [];
  if (!filled('likes') && !filled('dislikes')) missing.push(likesOrDislikesLabel);
  for (const k of ADDRESS_KEYS) if (!filled(k)) missing.push(labels[k]);
  return missing;
}
