import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api.js';
import Giftee from '../screens/Giftee.jsx';

const CARD = {
  drawn: true, assigned: true, name: 'Вера', card_ready: true, likes: 'чай', dislikes: '',
  address: { fio: 'Имя', country: 'Страна', city: 'Город', zip: '1', line: 'улица', phone: '1' },
  budget: '', gift_deadline: null, gift_status: 'pending', sent_at: null, tracking: null,
};
const SENT_AT = '2026-12-05T09:00:00Z';
const TRACK = 'RB123456789CN';
const HINT = 'Нажми кнопку, когда будет трек, или оставь пустым. По треку может быть видно город и страну отправления.';

const fakeApi = (data = CARD, post) => ({
  get: vi.fn(async () => data),
  post: vi.fn(post || (async (_, body) => ({ gift_status: 'sent', sent_at: SENT_AT, tracking: body.tracking || null }))),
});
const setClipboard = (value) => Object.defineProperty(navigator, 'clipboard', { value, configurable: true });
afterEach(() => { setClipboard(undefined); vi.restoreAllMocks(); });

const open = async () => userEvent.click(await screen.findByRole('button', { name: 'Отправил подарок' }));
const field = () => screen.getByLabelText('Трек-номер (если есть)');
const confirm = () => userEvent.click(screen.getByRole('button', { name: 'Да, отправил' }));

describe('the "I sent the gift" dialog: tracking number', () => {
  it('has an optional field with the hint about the city and country', async () => {
    render(<Giftee api={fakeApi()} />);
    await open();
    expect(field()).toBeInTheDocument();
    expect(field()).not.toBeRequired();
    expect(field()).toHaveAttribute('maxlength', '120');
    expect(field()).toHaveAccessibleDescription(HINT);
  });

  it('keeps the focus in the field while typing (it must not jump to a button)', async () => {
    render(<Giftee api={fakeApi()} />);
    await open();
    await userEvent.type(field(), 'ab c');
    expect(field()).toHaveFocus();
    expect(field()).toHaveValue('ab c');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('an empty field is fine and sends the same request as before', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await open();
    await confirm();
    expect(api.post).toHaveBeenCalledWith('/api/giftee/sent', {});
    expect(await screen.findByText('Подарок отправлен ✓')).toBeInTheDocument();
    expect(screen.queryByText(/Трек-номер:/)).toBeNull();                    // no line without a tracking number
    expect(screen.queryByRole('button', { name: 'Скопировать' })).toBeNull();
  });

  it('spaces only count as empty', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await open();
    await userEvent.type(field(), '   ');
    await confirm();
    expect(api.post).toHaveBeenCalledWith('/api/giftee/sent', {});
  });

  it('sends the trimmed number and then shows it as "Трек-номер: ..." with a copy button', async () => {
    const writeText = vi.fn(async () => {});
    setClipboard({ writeText });
    const api = fakeApi();
    render(<Giftee api={api} />);
    await open();
    await userEvent.type(field(), `  ${TRACK}  `);
    await confirm();
    expect(api.post).toHaveBeenCalledWith('/api/giftee/sent', { tracking: TRACK });
    expect(await screen.findByText(`Трек-номер: ${TRACK}`)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Скопировать' }));
    expect(writeText).toHaveBeenCalledWith(TRACK);
    expect(await screen.findByText('Скопировано ✓')).toBeInTheDocument();
  });

  it('"not yet" sends nothing', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await open();
    await userEvent.type(field(), TRACK);
    await userEvent.click(screen.getByRole('button', { name: 'Ещё нет' }));
    expect(api.post).not.toHaveBeenCalled();
  });

  it('a refused number says what is wrong and is still in the field when the dialog is opened again', async () => {
    const api = fakeApi(CARD, async () => { throw new ApiError(422, 'invalid_request', { fields: ['tracking'] }); });
    render(<Giftee api={api} />);
    await open();
    await userEvent.type(field(), TRACK);
    await confirm();
    expect(await screen.findByText(/Трек-номер не принят/)).toBeInTheDocument();
    expect(screen.queryByText('Подарок отправлен ✓')).toBeNull();
    await open();
    expect(field()).toHaveValue(TRACK);
  });

  it('offers selectable text when the clipboard is missing', async () => {
    setClipboard(undefined);
    render(<Giftee api={fakeApi({ ...CARD, gift_status: 'sent', sent_at: SENT_AT, tracking: TRACK })} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Скопировать' }));
    const box = await screen.findByLabelText('Скопируй вручную');
    expect(box).toHaveValue(TRACK);
    expect(box).toHaveAttribute('readonly');
    await waitFor(() => expect(screen.queryByText('Скопировано ✓')).toBeNull());
  });
});

describe('the tracking number on the screen', () => {
  it('is shown when the server already has it (the page was reopened)', async () => {
    render(<Giftee api={fakeApi({ ...CARD, gift_status: 'sent', sent_at: SENT_AT, tracking: TRACK })} />);
    expect(await screen.findByText(`Трек-номер: ${TRACK}`)).toBeInTheDocument();
  });

  it('is not shown before the gift is marked, and not without a number', async () => {
    const { unmount } = render(<Giftee api={fakeApi({ ...CARD, tracking: TRACK })} />);
    await screen.findByRole('heading', { name: 'Вера' });
    expect(screen.queryByText(/Трек-номер:/)).toBeNull();
    unmount();
    render(<Giftee api={fakeApi({ ...CARD, gift_status: 'sent', sent_at: SENT_AT, tracking: null })} />);
    await screen.findByText('Подарок отправлен ✓');
    expect(screen.queryByText(/Трек-номер:/)).toBeNull();
  });

  it('is plain text: markup is not rendered and a link is not made', async () => {
    const evil = '<img src=x onerror=alert(1)><a href="https://evil.test">x</a> https://evil.test/track';
    const { container } = render(<Giftee api={fakeApi({ ...CARD, gift_status: 'sent', sent_at: SENT_AT, tracking: evil })} />);
    expect(await screen.findByText(`Трек-номер: ${evil}`)).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('[onerror]')).toBeNull();
    expect(container.querySelector('.tracking-line a')).toBeNull();            // not even for something URL-shaped
    expect(container.querySelector('.tracking-line').children).toHaveLength(0);
    const links = container.querySelectorAll('a');                             // the one link is the parcel check,
    expect(links).toHaveLength(1);                                             // and it goes to the tracker, not to the text
    expect(links[0].getAttribute('href').startsWith('https://t.17track.net/ru#nums=')).toBe(true);
  });

  it('an XSS string typed into the dialog comes back as text too', async () => {
    const evil = '<img src=x onerror=alert(1)>';
    const { container } = render(<Giftee api={fakeApi()} />);
    await open();
    await userEvent.type(field(), evil, { skipClick: false });
    await confirm();
    expect(await screen.findByText(`Трек-номер: ${evil}`)).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
    expect(document.body.querySelector('img')).toBeNull();
  });
});
