import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api.js';
import IncomingGift from '../components/IncomingGift.jsx';
import Giftee from '../screens/Giftee.jsx';

// "Where to pick it up": a second, optional field of the "I sent the gift" dialog. Only invented places here.
const CARD = {
  drawn: true, assigned: true, name: 'Вера', card_ready: true, likes: 'чай', dislikes: '',
  address: { fio: 'Имя', country: 'Страна', city: 'Город', zip: '1', line: 'улица', phone: '1' },
  budget: '', gift_deadline: null, gift_status: 'pending', sent_at: null, tracking: null, pickup: null,
};
const STATE = {
  now: '2026-12-06T10:00:00Z', phase: 'drawn', is_admin: false, event_name: 'Зимний обмен', timezone: 'Europe/Moscow',
  draw_at: null, drawn_at: '2026-12-03T09:30:00Z', lock_at: null, gift_deadline: null, budget: '', participants: [],
};
const SENT_AT = '2026-12-05T09:00:00Z';
const TRACK = 'RB123456789CN';
const PICK = 'Пункт выдачи «Ёлочка», ул. Выдуманная, 7';
const HINT = 'Трек-номер вводится в поле выше, а не здесь. Сюда только место, где подопечный сможет забрать посылку.';
const LABEL = 'Где забирать (пункт выдачи или адрес)';

const fakeApi = (data = CARD, post) => ({
  get: vi.fn(async () => data),
  post: vi.fn(post || (async (_, body) => ({
    gift_status: 'sent', sent_at: SENT_AT, tracking: body.tracking || null, pickup: body.pickup || null,
  }))),
});
afterEach(() => { vi.restoreAllMocks(); });

const open = async () => userEvent.click(await screen.findByRole('button', { name: 'Отправил подарок' }));
const trackField = () => screen.getByLabelText('Трек-номер (если есть)');
const pickupField = () => screen.getByLabelText(LABEL);
const confirm = () => userEvent.click(screen.getByRole('button', { name: 'Да, отправил' }));

describe('the "I sent the gift" dialog: where to pick it up', () => {
  it('has a separate optional field, with the hint that the tracking number goes in the field above', async () => {
    render(<Giftee api={fakeApi()} />);
    await open();
    expect(pickupField()).toBeInTheDocument();
    expect(pickupField()).not.toBeRequired();
    expect(pickupField()).toHaveAttribute('maxlength', '200');
    expect(pickupField()).toHaveAccessibleDescription(HINT);
    expect(pickupField()).not.toBe(trackField());
    expect(trackField()).toHaveAttribute('maxlength', '120');           // the tracking field is as it was
  });

  it('keeps the focus in the field while typing', async () => {
    render(<Giftee api={fakeApi()} />);
    await open();
    await userEvent.type(pickupField(), 'ab c');
    expect(pickupField()).toHaveFocus();
    expect(pickupField()).toHaveValue('ab c');
    expect(trackField()).toHaveValue('');
  });

  it('an empty field is fine and sends the same request as before', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await open();
    await confirm();
    expect(api.post).toHaveBeenCalledWith('/api/giftee/sent', {});
    expect(await screen.findByText('Подарок отправлен ✓')).toBeInTheDocument();
    expect(screen.queryByText(/Где забирать:/)).toBeNull();                  // no line without a place
  });

  it('spaces only count as empty', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await open();
    await userEvent.type(pickupField(), '   ');
    await confirm();
    expect(api.post).toHaveBeenCalledWith('/api/giftee/sent', {});
  });

  it('sends the trimmed place, and then shows it as "Где забирать: ..." on the giver\'s own screen', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await open();
    await userEvent.type(pickupField(), `  ${PICK}  `);
    await confirm();
    expect(api.post).toHaveBeenCalledWith('/api/giftee/sent', { pickup: PICK });
    expect(await screen.findByText(`Где забирать: ${PICK}`)).toBeInTheDocument();
    expect(screen.queryByText(/Трек-номер:/)).toBeNull();
  });

  it('sends both, each in its own field of the request', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await open();
    await userEvent.type(trackField(), TRACK);
    await userEvent.type(pickupField(), PICK);
    await confirm();
    expect(api.post).toHaveBeenCalledWith('/api/giftee/sent', { tracking: TRACK, pickup: PICK });
    expect(await screen.findByText(`Трек-номер: ${TRACK}`)).toBeInTheDocument();
    expect(screen.getByText(`Где забирать: ${PICK}`)).toBeInTheDocument();
  });

  it('"not yet" sends nothing', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await open();
    await userEvent.type(pickupField(), PICK);
    await userEvent.click(screen.getByRole('button', { name: 'Ещё нет' }));
    expect(api.post).not.toHaveBeenCalled();
  });

  it('a refused place says what is wrong and is still in the field when the dialog is opened again', async () => {
    const api = fakeApi(CARD, async () => { throw new ApiError(422, 'invalid_request', { fields: ['pickup'] }); });
    render(<Giftee api={api} />);
    await open();
    await userEvent.type(pickupField(), PICK);
    await confirm();
    expect(await screen.findByText(/Место выдачи не принято/)).toBeInTheDocument();
    expect(screen.queryByText(/Трек-номер не принят/)).toBeNull();
    expect(screen.queryByText('Подарок отправлен ✓')).toBeNull();
    await open();
    expect(pickupField()).toHaveValue(PICK);
  });

  it('names both fields when the server refuses both', async () => {
    const api = fakeApi(CARD, async () => { throw new ApiError(422, 'invalid_request', { fields: ['pickup', 'tracking'] }); });
    render(<Giftee api={api} />);
    await open();
    await userEvent.type(trackField(), TRACK);
    await userEvent.type(pickupField(), PICK);
    await confirm();
    expect(await screen.findByText(/Трек-номер не принят.*Место выдачи не принято/)).toBeInTheDocument();
  });
});

describe('the pickup place on the giver\'s screen', () => {
  it('is shown when the server already has it (the page was reopened)', async () => {
    render(<Giftee api={fakeApi({ ...CARD, gift_status: 'sent', sent_at: SENT_AT, pickup: PICK })} />);
    expect(await screen.findByText(`Где забирать: ${PICK}`)).toBeInTheDocument();
  });

  it('is not shown before the gift is marked, and not without a place', async () => {
    const { unmount } = render(<Giftee api={fakeApi({ ...CARD, pickup: PICK })} />);
    await screen.findByRole('heading', { name: 'Вера' });
    expect(screen.queryByText(/Где забирать:/)).toBeNull();
    unmount();
    render(<Giftee api={fakeApi({ ...CARD, gift_status: 'sent', sent_at: SENT_AT, pickup: null })} />);
    await screen.findByText('Подарок отправлен ✓');
    expect(screen.queryByText(/Где забирать:/)).toBeNull();
  });

  it('is plain text, and the only link on the screen goes to the tracking site and has no trace of it', async () => {
    const evil = '<img src=x onerror=alert(1)><a href="https://evil.test">x</a> https://evil.test/p';
    const { container } = render(
      <Giftee api={fakeApi({ ...CARD, gift_status: 'sent', sent_at: SENT_AT, tracking: TRACK, pickup: evil })} />);
    expect(await screen.findByText(`Где забирать: ${evil}`)).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('[onerror]')).toBeNull();
    expect(container.querySelector('.pickup-line').children).toHaveLength(0);
    const links = container.querySelectorAll('a');
    expect(links).toHaveLength(1);
    expect(links[0].getAttribute('href')).toBe('https://t.17track.net/ru#nums=RB123456789CN');
  });

  it('with a place and no tracking number there is no parcel link at all', async () => {
    const { container } = render(
      <Giftee api={fakeApi({ ...CARD, gift_status: 'sent', sent_at: SENT_AT, pickup: PICK })} />);
    await screen.findByText(`Где забирать: ${PICK}`);
    expect(container.querySelectorAll('a')).toHaveLength(0);
  });
});

describe('the "Тебе отправили подарок" block: where to pick it up', () => {
  const settled = async (api) => {
    await vi.waitFor(() => expect(api.get).toHaveBeenCalled());
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
  };
  const gift = (extra) => ({ get: vi.fn(async () => ({ sent: true, sent_at: SENT_AT, tracking: null, pickup: null, ...extra })) });

  it('shows the place as its own line, next to the tracking number', async () => {
    render(<IncomingGift state={STATE} api={gift({ tracking: TRACK, pickup: PICK })} />);
    expect(await screen.findByText(`Трек-номер: ${TRACK}`)).toBeInTheDocument();
    expect(screen.getByText(`Где забирать: ${PICK}`)).toBeInTheDocument();
  });

  it('shows the place when there is no tracking number', async () => {
    render(<IncomingGift state={STATE} api={gift({ pickup: PICK })} />);
    expect(await screen.findByText('Трек не указан')).toBeInTheDocument();
    expect(screen.getByText(`Где забирать: ${PICK}`)).toBeInTheDocument();
  });

  it('shows no line when there is no place', async () => {
    const api = gift({ tracking: TRACK });
    render(<IncomingGift state={STATE} api={api} />);
    await screen.findByText(`Трек-номер: ${TRACK}`);
    await settled(api);
    expect(screen.queryByText(/Где забирать:/)).toBeNull();
  });

  it('the parcel link carries the tracking number and nothing of the place', async () => {
    const { container } = render(<IncomingGift state={STATE} api={gift({ tracking: TRACK, pickup: PICK })} />);
    const link = await screen.findByRole('link', { name: 'Проверить посылку' });
    expect(link).toHaveAttribute('href', 'https://t.17track.net/ru#nums=RB123456789CN');
    expect(container.querySelectorAll('a')).toHaveLength(1);
    expect(decodeURIComponent(link.getAttribute('href'))).not.toContain('Ёлочка');
  });

  it('is plain text: markup is not rendered and no link is made from it', async () => {
    const evil = '<img src=x onerror=alert(1)> https://evil.test/p';
    const { container } = render(<IncomingGift state={STATE} api={gift({ pickup: evil })} />);
    expect(await screen.findByText(`Где забирать: ${evil}`)).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('[onerror]')).toBeNull();
    expect(container.querySelectorAll('a')).toHaveLength(0);
  });

  it('nothing at all is shown before the gift is sent, whatever the answer carries', async () => {
    const api = { get: vi.fn(async () => ({ sent: false, sent_at: null, tracking: null, pickup: PICK })) };
    let container;
    await act(async () => { ({ container } = render(<IncomingGift state={STATE} api={api} />)); });
    await settled(api);
    expect(container).toBeEmptyDOMElement();
  });
});
