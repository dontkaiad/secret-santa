import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import IncomingGift from '../components/IncomingGift.jsx';

const STATE = {
  now: '2026-12-06T10:00:00Z', phase: 'drawn', is_admin: false, event_name: 'Зимний обмен', timezone: 'Europe/Moscow',
  draw_at: null, drawn_at: '2026-12-03T09:30:00Z', lock_at: null, gift_deadline: null, budget: '', participants: [],
};
const SENT_AT = '2026-12-05T09:00:00Z';                     // 12:00 in Moscow
const TRACK = 'RB123456789CN';
const NOT_SENT = { sent: false, sent_at: null, tracking: null };
// The answer has been asked for AND applied: without this a negative check could look at the page too early.
const settled = async (api) => {
  await vi.waitFor(() => expect(api.get).toHaveBeenCalled());
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
};
const fakeApi = (gift) => ({ get: vi.fn(async () => gift) });
const setClipboard = (value) => Object.defineProperty(navigator, 'clipboard', { value, configurable: true });
afterEach(() => { setClipboard(undefined); vi.restoreAllMocks(); });

describe('the "Тебе отправили подарок" block', () => {
  it('shows the date (Moscow time), the number, "Скопировать" and "Проверить посылку"', async () => {
    const writeText = vi.fn(async () => {});
    setClipboard({ writeText });
    const api = fakeApi({ sent: true, sent_at: SENT_AT, tracking: TRACK });
    render(<IncomingGift state={STATE} api={api} />);
    expect(await screen.findByRole('heading', { name: 'Тебе отправили подарок 🎁' })).toBeInTheDocument();
    expect(api.get).toHaveBeenCalledWith('/api/gift');
    expect(screen.getByText('Отправлено 5 декабря 2026 г. в 12:00 МСК')).toBeInTheDocument();
    expect(screen.getByText(`Трек-номер: ${TRACK}`)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Скопировать' }));
    expect(writeText).toHaveBeenCalledWith(TRACK);
    const link = screen.getByRole('link', { name: 'Проверить посылку' });
    expect(link).toHaveAttribute('href', 'https://t.17track.net/ru#nums=RB123456789CN');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('the date follows DISPLAY_TIMEZONE, not the browser', async () => {
    render(<IncomingGift state={{ ...STATE, timezone: 'Asia/Tokyo' }}
      api={fakeApi({ sent: true, sent_at: SENT_AT, tracking: TRACK })} />);
    expect(await screen.findByText('Отправлено 5 декабря 2026 г. в 18:00 GMT+9')).toBeInTheDocument();
  });

  it('without a number it says "Трек не указан" and offers neither copy nor the parcel link', async () => {
    render(<IncomingGift state={STATE} api={fakeApi({ sent: true, sent_at: SENT_AT, tracking: null })} />);
    expect(await screen.findByText('Трек не указан')).toBeInTheDocument();
    expect(screen.getByText(/Отправлено 5 декабря 2026/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Скопировать' })).toBeNull();
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('is plain text: markup in the number is not rendered, and the only link goes to the tracker', async () => {
    const evil = '<img src=x onerror=alert(1)><a href="https://evil.test">x</a>';
    const { container } = render(<IncomingGift state={STATE} api={fakeApi({ sent: true, sent_at: SENT_AT, tracking: evil })} />);
    expect(await screen.findByText(`Трек-номер: ${evil}`)).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('[onerror]')).toBeNull();
    const links = container.querySelectorAll('a');
    expect(links).toHaveLength(1);
    expect(links[0].getAttribute('href')).toBe(`https://t.17track.net/ru#nums=${encodeURIComponent(evil)}`);
    expect(container.querySelector('[style]')).toBeNull();
  });

  it.each([
    ['not sent yet', NOT_SENT],
    ['an empty answer', {}],
    ['sent is not exactly true', { sent: 'true', sent_at: SENT_AT, tracking: TRACK }],
  ])('has no block at all when %s: nothing, not even "not yet"', async (_, gift) => {
    const api = fakeApi(gift);
    const { container } = render(<IncomingGift state={STATE} api={api} />);
    await settled(api);
    expect(container).toBeEmptyDOMElement();
    expect(document.body.textContent).not.toMatch(/ещё не|не отправ|ожида|подарок/i);
  });

  it('does not even ask before the draw', async () => {
    const api = fakeApi({ sent: true, sent_at: SENT_AT, tracking: TRACK });
    const { container } = render(<IncomingGift state={{ ...STATE, phase: 'collecting' }} api={api} />);
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
    expect(api.get).not.toHaveBeenCalled();
    expect(container).toBeEmptyDOMElement();
  });

  it('shows nothing when the request fails', async () => {
    const api = { get: vi.fn(async () => { throw new Error('boom'); }) };
    const { container } = render(<IncomingGift state={STATE} api={api} />);
    await settled(api);
    expect(container).toBeEmptyDOMElement();
  });

  it('asks again when the tab comes back to the front', async () => {
    const answers = [NOT_SENT, { sent: true, sent_at: SENT_AT, tracking: TRACK }];
    const api = { get: vi.fn(async () => answers.shift() || answers[0]) };
    render(<IncomingGift state={STATE} api={api} />);
    await settled(api);
    expect(screen.queryByText(/Тебе отправили/)).toBeNull();
    document.dispatchEvent(new Event('visibilitychange'));
    expect(await screen.findByText('Тебе отправили подарок 🎁')).toBeInTheDocument();
  });
});

describe('on the home screen', () => {
  const app = (gift, state = STATE) => ({
    get: vi.fn(async (path) => (path === '/api/state' ? state : path === '/api/gift' ? gift : {})),
    post: vi.fn(), put: vi.fn(),
  });

  it('the block appears above the tiles once the gift was sent', async () => {
    render(<App api={app({ sent: true, sent_at: SENT_AT, tracking: TRACK })} />);
    expect(await screen.findByRole('heading', { name: 'Тебе отправили подарок 🎁' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Проверить посылку' })).toBeInTheDocument();
  });

  it('there is no block while nothing was sent', async () => {
    const api = app(NOT_SENT);
    render(<App api={api} />);
    await screen.findByRole('heading', { level: 1, name: 'Зимний обмен' });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
    expect(api.get).toHaveBeenCalledWith('/api/gift');                     // it asked, and was told "not yet"
    expect(screen.queryByText(/Тебе отправили/)).toBeNull();
    expect(screen.queryByRole('link', { name: 'Проверить посылку' })).toBeNull();
  });
});
