import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import { ApiError } from '../api.js';
import { addressLines, copyText, formatAddress } from '../address.js';
import { formatMoment } from '../format.js';
import Giftee from '../screens/Giftee.jsx';

const ADDRESS = { fio: 'Имя Фамилия', country: 'Страна', city: 'Город', zip: '123456', line: 'улица, дом, кв. 5', phone: '+0 000 000' };
const CARD = {
  drawn: true, assigned: true, name: 'Вера', card_ready: true,
  likes: 'сладкое\nкниги', dislikes: 'лакрица', address: ADDRESS,
  budget: '1500 ₽', gift_deadline: '2026-12-20T12:00:00Z', gift_status: 'pending', sent_at: null,
};
const BLOCK = 'Имя Фамилия\nулица, дом, кв. 5\n123456 Город\nСтрана\n+0 000 000';

function fakeApi(data = CARD, post) {
  return {
    get: vi.fn(async () => data),
    post: vi.fn(post || (async () => ({ gift_status: 'sent', sent_at: '2026-12-05T09:00:00Z' }))),
  };
}
const setClipboard = (value) => Object.defineProperty(navigator, 'clipboard', { value, configurable: true });
afterEach(() => { setClipboard(undefined); vi.restoreAllMocks(); });

describe('Giftee: before the draw', () => {
  it('shows a gentle "too early" and nothing that hints at the roster', async () => {
    const api = fakeApi({ drawn: false });
    const { container } = render(<Giftee api={api} />);
    expect(await screen.findByRole('heading', { name: 'Ещё рано' })).toBeInTheDocument();
    expect(screen.queryByRole('button')).toBeNull();
    expect(container.textContent).not.toMatch(/\d/);                  // no counts, no pairs
    expect(api.post).not.toHaveBeenCalled();
  });

  it('says so when the draw happened but this person has nobody assigned', async () => {
    render(<Giftee api={fakeApi({ drawn: true, assigned: false })} />);
    expect(await screen.findByRole('heading', { name: 'Пока никого нет' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Отправил подарок' })).toBeNull();
  });
});

describe('Giftee: the card', () => {
  it('shows name, likes, dislikes, address, budget and deadline in the viewer timezone', async () => {
    render(<Giftee api={fakeApi()} />);
    expect(await screen.findByRole('heading', { name: 'Вера' })).toBeInTheDocument();
    expect(screen.getByText(/сладкое/)).toBeInTheDocument();
    expect(screen.getByText('лакрица')).toBeInTheDocument();
    expect(screen.getByText(/улица, дом, кв\. 5/)).toBeInTheDocument();
    expect(screen.getByText('1500 ₽')).toBeInTheDocument();
    expect(screen.getByText(formatMoment('2026-12-20T12:00:00Z'))).toBeInTheDocument();
    expect(screen.queryByText(/не заполнил/)).toBeNull();
  });

  it('never names or hints at the giver', async () => {
    const { container } = render(<Giftee api={fakeApi()} />);
    await screen.findByRole('heading', { name: 'Вера' });
    expect(container.textContent).not.toMatch(/даритель|тебе дарит|от кого/i);
  });

  it('renders every value as plain text, never as markup', async () => {
    const evil = '<img src=x onerror=alert(1)>';
    const data = { ...CARD, name: evil, likes: evil, dislikes: evil, budget: evil,
      address: Object.fromEntries(Object.keys(ADDRESS).map((k) => [k, evil])) };
    const { container } = render(<Giftee api={fakeApi(data)} />);
    await screen.findByText(evil, { selector: 'h2' });
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('[onerror]')).toBeNull();
    expect(container.textContent).toContain(evil);
  });

  it('hides empty fields instead of showing them as data, and says the card is not filled in', async () => {
    const data = { ...CARD, card_ready: false, likes: '', dislikes: '', budget: '', gift_deadline: null,
      address: { fio: '', country: '', city: '', zip: '', line: '', phone: '' } };
    const { container } = render(<Giftee api={fakeApi(data)} />);
    expect(await screen.findByText(/Подопечный ещё не заполнил карточку/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Вера' })).toBeInTheDocument();
    for (const label of ['Любит', 'Не любит', 'Бюджет', 'Отправить до']) expect(screen.queryByText(label)).toBeNull();
    expect(screen.queryByRole('button', { name: 'Скопировать адрес' })).toBeNull();
    expect(container.querySelector('.address-block')).toBeNull();
    expect(screen.getByRole('button', { name: 'Отправил подарок' })).toBeInTheDocument();     // still available
  });

  it('shows only what exists when the card is partly filled', async () => {
    const data = { ...CARD, card_ready: false, dislikes: '', address: { ...ADDRESS, phone: '', line: '' } };
    render(<Giftee api={fakeApi(data)} />);
    await screen.findByText(/ещё не заполнил/);
    expect(screen.getByText('Любит')).toBeInTheDocument();
    expect(screen.queryByText('Не любит')).toBeNull();
    expect(screen.getByText(/Имя Фамилия/)).toBeInTheDocument();
  });
});

describe('Giftee: copying the address', () => {
  it('builds the block in mail-form order and skips empty parts', () => {
    expect(formatAddress(ADDRESS)).toBe(BLOCK);
    expect(addressLines({ fio: 'А', country: 'С', city: '', zip: '99', line: '', phone: '' })).toEqual(['А', '99', 'С']);
    expect(addressLines({ fio: '  ', country: '', city: 'Г', zip: '', line: '', phone: '' })).toEqual(['Г']);
    expect(formatAddress({})).toBe('');
  });

  it('copies the exact block and confirms', async () => {
    const writeText = vi.fn(async () => {});
    setClipboard({ writeText });
    render(<Giftee api={fakeApi()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Скопировать адрес' }));
    expect(writeText).toHaveBeenCalledWith(BLOCK);
    expect(await screen.findByText('Скопировано ✓')).toBeInTheDocument();
    expect(screen.queryByLabelText('Скопируй вручную')).toBeNull();
  });

  it('copies exactly what is shown on screen', async () => {
    const writeText = vi.fn(async () => {});
    setClipboard({ writeText });
    const { container } = render(<Giftee api={fakeApi()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Скопировать адрес' }));
    expect(container.querySelector('.address-block').textContent).toBe(writeText.mock.calls[0][0]);
  });

  it('offers selectable text when there is no clipboard', async () => {
    setClipboard(undefined);
    render(<Giftee api={fakeApi()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Скопировать адрес' }));
    const box = await screen.findByLabelText('Скопируй вручную');
    expect(box).toHaveValue(BLOCK);
    expect(box).toHaveAttribute('readonly');
    expect(screen.getByText(/Выдели текст ниже/)).toBeInTheDocument();
    expect(screen.queryByText('Скопировано ✓')).toBeNull();
    await waitFor(() => expect(document.activeElement === box || box.selectionEnd - box.selectionStart === BLOCK.length).toBe(true));
  });

  it('offers selectable text when the clipboard refuses', async () => {
    setClipboard({ writeText: vi.fn(async () => { throw new Error('denied'); }) });
    render(<Giftee api={fakeApi()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Скопировать адрес' }));
    expect(await screen.findByLabelText('Скопируй вручную')).toHaveValue(BLOCK);
  });

  it('copyText reports which way it went', async () => {
    expect(await copyText('x', { writeText: async () => {} })).toBe('copied');
    expect(await copyText('x', { writeText: async () => { throw new Error(); } })).toBe('manual');
    expect(await copyText('x', undefined)).toBe('manual');
    expect(await copyText('x', {})).toBe('manual');
  });
});

describe('Giftee: "I sent the gift"', () => {
  it('asks first; "not yet" sends nothing', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Отправил подарок' }));
    expect(screen.getByRole('dialog')).toHaveTextContent('Подарок уже в пути?');
    expect(screen.getByRole('dialog')).toHaveTextContent('без твоего имени');
    await userEvent.click(screen.getByRole('button', { name: 'Ещё нет' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('confirming marks it sent, shows the status and removes the button', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Отправил подарок' }));
    await userEvent.click(screen.getByRole('button', { name: 'Да, отправил' }));
    expect(api.post).toHaveBeenCalledWith('/api/giftee/sent', {});
    expect(await screen.findByText('Подарок отправлен ✓')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Отправил подарок' })).toBeNull();
    expect(screen.getByText(new RegExp('Отмечено'))).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/уведомл/i);          // nothing about messages to the giftee
  });

  it('a second press is impossible: one request even on a double click', async () => {
    let resolve;
    const api = fakeApi(CARD, () => new Promise((r) => { resolve = () => r({ gift_status: 'sent', sent_at: '2026-12-05T09:00:00Z' }); }));
    render(<Giftee api={api} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Отправил подарок' }));
    const yes = screen.getByRole('button', { name: 'Да, отправил' });
    await userEvent.dblClick(yes);
    expect(screen.getByRole('button', { name: 'Отмечаем…' })).toBeDisabled();
    resolve();
    await screen.findByText('Подарок отправлен ✓');
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('on a network error says so, keeps the status and lets you try again', async () => {
    let fail = true;
    const api = fakeApi(CARD, async () => {
      if (fail) throw new ApiError(0, 'network');
      return { gift_status: 'sent', sent_at: '2026-12-05T09:00:00Z' };
    });
    render(<Giftee api={api} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Отправил подарок' }));
    await userEvent.click(screen.getByRole('button', { name: 'Да, отправил' }));
    expect(await screen.findByText(/Нет связи/)).toBeInTheDocument();
    expect(screen.queryByText('Подарок отправлен ✓')).toBeNull();
    const again = screen.getByRole('button', { name: 'Отправил подарок' });
    expect(again).toBeEnabled();
    fail = false;
    await userEvent.click(again);
    await userEvent.click(screen.getByRole('button', { name: 'Да, отправил' }));
    expect(await screen.findByText('Подарок отправлен ✓')).toBeInTheDocument();
    expect(screen.queryByText(/Нет связи/)).toBeNull();
  });

  it('shows "sent" straight away when it was already marked, with no button', async () => {
    render(<Giftee api={fakeApi({ ...CARD, gift_status: 'sent', sent_at: '2026-12-05T09:00:00Z' })} />);
    expect(await screen.findByText('Подарок отправлен ✓')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Отправил подарок' })).toBeNull();
  });
});

describe('Giftee: staying current', () => {
  it('re-reads the card when the tab comes back to the front', async () => {
    const api = fakeApi();
    render(<Giftee api={api} />);
    await screen.findByText(/улица, дом, кв\. 5/);
    expect(api.get).toHaveBeenCalledTimes(1);
    api.get.mockResolvedValueOnce({ ...CARD, address: { ...ADDRESS, line: 'исправленный адрес' } });
    act(() => { document.dispatchEvent(new Event('visibilitychange')); });
    expect(await screen.findByText(/исправленный адрес/)).toBeInTheDocument();
    expect(api.get).toHaveBeenCalledTimes(2);
  });

  it('re-reads it every time the screen is opened', async () => {
    const api = {
      get: vi.fn(async (path) => (path === '/api/giftee' ? CARD : { now: '2026-12-01T10:00:00Z', phase: 'drawn',
        is_admin: false, event_name: 'Зимний обмен', participants: [] })),
      post: vi.fn(),
    };
    render(<App api={api} />);
    const open = async () => { await userEvent.click(await screen.findByRole('button', { name: 'Подопечный' })); await screen.findByRole('heading', { name: 'Вера' }); };
    const giftee = () => api.get.mock.calls.filter(([p]) => p === '/api/giftee').length;
    await open();
    expect(giftee()).toBe(1);
    await userEvent.click(screen.getByRole('button', { name: 'Главная' }));
    await open();
    expect(giftee()).toBe(2);
  });

  it('shows a plain-words error with a retry when loading fails', async () => {
    const api = { get: vi.fn().mockRejectedValueOnce(new ApiError(500, 'oops_9921')).mockResolvedValue(CARD), post: vi.fn() };
    render(<Giftee api={api} />);
    expect(await screen.findByText(/Что-то пошло не так/)).toBeInTheDocument();
    expect(screen.queryByText(/9921/)).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Попробовать ещё раз' }));
    expect(await screen.findByRole('heading', { name: 'Вера' })).toBeInTheDocument();
  });
});
