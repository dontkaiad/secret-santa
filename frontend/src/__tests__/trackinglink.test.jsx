import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Giftee from '../screens/Giftee.jsx';
import { TRACK_URL_TEMPLATE, trackingUrl } from '../trackingLink.js';

const CARD = {
  drawn: true, assigned: true, name: 'Вера', card_ready: true, likes: 'чай', dislikes: '',
  address: { fio: 'Имя', country: 'Страна', city: 'Город', zip: '1', line: 'улица', phone: '1' },
  budget: '', gift_deadline: null, gift_status: 'sent', sent_at: '2026-12-05T09:00:00Z', tracking: null,
};
const fakeApi = (tracking) => ({ get: vi.fn(async () => ({ ...CARD, tracking })), post: vi.fn() });
const link = () => screen.getByRole('link', { name: 'Проверить посылку' });
afterEach(() => vi.restoreAllMocks());

const HOSTILE = [
  'javascript:alert(1)', 'JaVaScRiPt:alert(document.cookie)', 'data:text/html,<script>1</script>',
  'AB 12 CD', 'Трек№ёЯ-1', 'a#b', 'a?b=c', 'a&b=c&d', 'a#b?c&d e', 'a%20b', 'https://evil.test/x',
  '//evil.test/x', '\\\\evil.test', '../../x', '"><a href=//evil.test>', "a'b", '😀', 'x/y',
];

describe('the "Проверить посылку" link', () => {
  it('goes to exactly the template plus the encoded number', async () => {
    render(<Giftee api={fakeApi('RB123456789CN')} />);
    expect(await screen.findByText('Трек-номер: RB123456789CN')).toBeInTheDocument();
    expect(link()).toHaveAttribute('href', 'https://t.17track.net/ru#nums=RB123456789CN');
    expect(link().getAttribute('href')).toBe(TRACK_URL_TEMPLATE + encodeURIComponent('RB123456789CN'));
  });

  it('opens in a new tab without giving the new page a handle on this one', async () => {
    render(<Giftee api={fakeApi('RB1')} />);
    await screen.findByText('Трек-номер: RB1');
    expect(link()).toHaveAttribute('target', '_blank');
    expect(link()).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it.each(HOSTILE)('%j changes neither the scheme nor the host and stays a plain encoded value', async (value) => {
    render(<Giftee api={fakeApi(value)} />);
    await screen.findByText(`Трек-номер: ${value}`);
    const href = link().getAttribute('href');
    expect(href).toBe(`https://t.17track.net/ru#nums=${encodeURIComponent(value)}`);
    const url = new URL(href);
    expect([url.protocol, url.host, url.pathname, url.search, url.username, url.password])
      .toEqual(['https:', 't.17track.net', '/ru', '', '', '']);
    const nums = url.hash.slice('#nums='.length);
    expect(url.hash.startsWith('#nums=')).toBe(true);
    expect(nums).toMatch(/^[A-Za-z0-9\-_.!~*'()%]*$/);                    // no raw #, ?, &, space, quote or slash
    expect(decodeURIComponent(nums)).toBe(value);                         // and it is exactly the typed text
  });

  it('is shown only when there is a number', async () => {
    const { unmount } = render(<Giftee api={fakeApi(null)} />);
    await screen.findByText('Подарок отправлен ✓');
    expect(screen.queryByRole('link')).toBeNull();
    expect(screen.queryByText('Проверить посылку')).toBeNull();
    unmount();
    render(<Giftee api={fakeApi('')} />);
    await screen.findByText('Подарок отправлен ✓');
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('is not shown before the gift is marked as sent', async () => {
    render(<Giftee api={{ get: async () => ({ ...CARD, gift_status: 'pending', sent_at: null, tracking: 'RB1' }), post: vi.fn() }} />);
    await screen.findByRole('heading', { name: 'Вера' });
    expect(screen.queryByRole('link', { name: 'Проверить посылку' })).toBeNull();
  });

  it('is the only link on the screen, has no inline style, and nothing is requested before a click', async () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal('fetch', fetchSpy);
    const { container } = render(<Giftee api={fakeApi('RB1')} />);
    await screen.findByText('Трек-номер: RB1');
    expect(container.querySelectorAll('a')).toHaveLength(1);
    expect(link()).not.toHaveAttribute('style');
    expect(container.querySelector('[style]')).toBeNull();                // the CSP allows no inline style
    expect(container.querySelector('iframe, img, script, link, embed, object')).toBeNull();
    expect(fetchSpy).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it('tells the person where it leads and that nothing is sent before the click', async () => {
    render(<Giftee api={fakeApi('RB1')} />);
    expect(await screen.findByText(/Откроется сайт 17track в новой вкладке/)).toBeInTheDocument();
  });
});

describe('trackingUrl', () => {
  it('always starts with the template and never returns anything else', () => {
    for (const value of [...HOSTILE, '', '0', 'ok']) {
      expect(trackingUrl(value).startsWith('https://t.17track.net/ru#nums=')).toBe(true);
      expect(trackingUrl(value)).toBe(TRACK_URL_TEMPLATE + encodeURIComponent(value));
    }
  });
});
