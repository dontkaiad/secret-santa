// The giftee's address as a ready-to-paste block, in the order mail forms ask
// for it: full name, street address, "postcode city", country, phone.
// Empty parts are skipped, so nothing empty is ever shown as data.
export function addressLines(address = {}) {
  const part = (key) => (address[key] || '').trim();
  const zipCity = [part('zip'), part('city')].filter(Boolean).join(' ');
  return [part('fio'), part('line'), zipCity, part('country'), part('phone')].filter(Boolean);
}

export function formatAddress(address) {
  return addressLines(address).join('\n');
}

// Returns 'copied' when the text is on the clipboard, otherwise 'manual': the
// caller then shows the text so it can be selected by hand. The clipboard API
// needs a secure context and a user gesture, and is missing in some old webviews.
export async function copyText(text, clipboard = typeof navigator !== 'undefined' ? navigator.clipboard : undefined) {
  if (!clipboard || typeof clipboard.writeText !== 'function') return 'manual';
  try {
    await clipboard.writeText(text);
    return 'copied';
  } catch {
    return 'manual';
  }
}
