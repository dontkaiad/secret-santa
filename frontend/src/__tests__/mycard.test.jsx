import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import { ApiError } from '../api.js';
import { formatMoment } from '../format.js';
import MyCard from '../screens/MyCard.jsx';

const LIMITS = { name: 100, likes: 1000, dislikes: 1000, addr_fio: 200, addr_country: 100,
  addr_city: 100, addr_zip: 20, addr_line: 300, addr_phone: 40 };
const FULL = { name: 'Борис', likes: 'чай', dislikes: '', addr_fio: 'Имя Фамилия', addr_country: 'Страна',
  addr_city: 'Город', addr_zip: '000', addr_line: 'Улица 1', addr_phone: '+0', ready: true, locked: false,
  limits: LIMITS, updated_at: '2026-12-01T10:00:00Z' };
const EMPTY = Object.fromEntries(Object.keys(LIMITS).map((k) => [k, '']));
const STATE = { now: '2026-12-01T10:00:00Z', phase: 'collecting', is_admin: false, event_name: 'Зимний обмен',
  lock_at: '2026-12-02T12:00:00Z', participants: [] };

function fakeApi(card = FULL, put) {
  return {
    get: vi.fn(async (path) => (path === '/api/me' ? card : STATE)),
    put: vi.fn(put || (async (_, changes) => ({ ...card, ...changes, ready: true }))),
  };
}
const label = (text) => screen.getByLabelText(text);

describe('MyCard: saving', () => {
  it('saves only what changed and says so', async () => {
    const api = fakeApi();
    render(<MyCard state={STATE} api={api} />);
    const likes = await screen.findByLabelText('Люблю');
    expect(screen.getByRole('button', { name: 'Сохранить' })).toBeDisabled();
    await userEvent.clear(likes);
    await userEvent.type(likes, 'какао');
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));
    expect(api.put).toHaveBeenCalledWith('/api/me', { likes: 'какао' });
    expect(await screen.findByText('Сохранено ✓')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Сохранить' })).toBeDisabled();   // clean again
  });

  it('shows the saving state and locks the form while the request runs', async () => {
    let finish;
    const api = fakeApi(FULL, () => new Promise((resolve) => { finish = () => resolve({ ...FULL, likes: 'x' }); }));
    render(<MyCard state={STATE} api={api} />);
    const likes = await screen.findByLabelText('Люблю');
    await userEvent.type(likes, 'x');
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));
    expect(screen.getByRole('button', { name: 'Сохраняем…' })).toBeDisabled();
    expect(label('Люблю')).toHaveAttribute('readonly');
    finish();
    expect(await screen.findByText('Сохранено ✓')).toBeInTheDocument();
  });

  it('keeps the edits and explains in plain words when saving fails', async () => {
    const api = fakeApi(FULL, async () => { throw new ApiError(0, 'network'); });
    render(<MyCard state={STATE} api={api} />);
    const likes = await screen.findByLabelText('Люблю');
    await userEvent.type(likes, '!');
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));
    expect(await screen.findByText(/Нет связи/)).toBeInTheDocument();
    expect(likes).toHaveValue('чай!');
    expect(screen.getByRole('button', { name: 'Сохранить' })).toBeEnabled();     // can retry
  });

  it('never shows server error codes', async () => {
    const api = fakeApi(FULL, async () => { throw new ApiError(500, 'db_exploded_4242'); });
    render(<MyCard state={STATE} api={api} />);
    await userEvent.type(await screen.findByLabelText('Люблю'), '!');
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));
    expect(await screen.findByText(/Что-то пошло не так/)).toBeInTheDocument();
    expect(screen.queryByText(/4242|exploded/)).toBeNull();
  });
});

describe('MyCard: locked', () => {
  it('is read-only from the start, with the lock date and no save button', async () => {
    render(<MyCard state={STATE} api={fakeApi({ ...FULL, locked: true })} />);
    await screen.findByLabelText('Люблю');
    expect(screen.getByText('🔒 Карточки закрыты')).toBeInTheDocument();
    expect(screen.getByText(new RegExp(formatMoment(STATE.lock_at).replace(/[()+]/g, '\\$&')))).toBeInTheDocument();
    for (const name of ['Как тебя зовут', 'Люблю', 'Не люблю', 'ФИО получателя', 'Страна', 'Город', 'Индекс', 'Адрес', 'Телефон']) {
      expect(label(name)).toHaveAttribute('readonly');
    }
    expect(screen.queryByRole('button', { name: 'Сохранить' })).toBeNull();
  });

  it('turns read-only and explains when the server answers 423', async () => {
    const api = fakeApi(FULL, async () => { throw new ApiError(423, 'profiles_locked'); });
    render(<MyCard state={STATE} api={api} />);
    await userEvent.type(await screen.findByLabelText('Люблю'), '!');
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));
    expect(await screen.findByText('🔒 Карточки закрыты')).toBeInTheDocument();
    expect(screen.getByText(/Карточки уже закрыты/)).toBeInTheDocument();
    expect(label('Люблю')).toHaveAttribute('readonly');
    expect(label('Люблю')).toHaveValue('чай!');                                // what was typed is not lost
    expect(screen.queryByRole('button', { name: 'Сохранить' })).toBeNull();
  });

  it('formats the lock moment in the viewer timezone and names the zone', () => {
    expect(formatMoment('2026-12-02T12:00:00Z', { timeZone: 'UTC' })).toMatch(/2 декабря 2026.*12:00.*UTC/);
    expect(formatMoment('2026-12-02T12:00:00Z', { timeZone: 'Asia/Tokyo' })).toMatch(/21:00/);
    expect(formatMoment('garbage')).toBe('');
  });
});

describe('MyCard: unsaved changes', () => {
  const warned = () => {
    const event = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  };

  it('asks the browser before closing or reloading only while there are unsaved edits', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    const likes = await screen.findByLabelText('Люблю');
    expect(warned()).toBe(false);
    await userEvent.type(likes, '!');
    expect(warned()).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));
    await screen.findByText('Сохранено ✓');
    expect(warned()).toBe(false);
  });

  it('is not dirty after typing and deleting the same thing', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    const likes = await screen.findByLabelText('Люблю');
    await userEvent.type(likes, 'ab');
    await userEvent.type(likes, '{Backspace}{Backspace}');
    expect(warned()).toBe(false);
    expect(screen.getByRole('button', { name: 'Сохранить' })).toBeDisabled();
  });

  it('stops other tabs from losing edits: stay keeps them, leave drops them', async () => {
    render(<App api={fakeApi()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Карточка' }));
    await userEvent.type(await screen.findByLabelText('Люблю'), '!');

    await userEvent.click(screen.getByRole('button', { name: 'Главная' }));
    expect(screen.getByRole('dialog')).toHaveTextContent('Есть несохранённые правки');
    await userEvent.click(screen.getByRole('button', { name: 'Остаться' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(label('Люблю')).toHaveValue('чай!');

    await userEvent.click(screen.getByRole('button', { name: 'Главная' }));
    await userEvent.click(screen.getByRole('button', { name: 'Уйти без сохранения' }));
    await waitFor(() => expect(screen.queryByLabelText('Люблю')).toBeNull());
    expect(screen.getByRole('heading', { name: 'Сбор карточек' })).toBeInTheDocument();
  });

  it('lets you switch tabs freely when nothing changed', async () => {
    render(<App api={fakeApi()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Карточка' }));
    await screen.findByLabelText('Люблю');
    await userEvent.click(screen.getByRole('button', { name: 'Главная' }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('Escape in the dialog means stay', async () => {
    render(<App api={fakeApi()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Карточка' }));
    await userEvent.type(await screen.findByLabelText('Люблю'), '!');
    await userEvent.click(screen.getByRole('button', { name: 'Главная' }));
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(label('Люблю')).toHaveValue('чай!');
  });
});

describe('MyCard: limits and formats', () => {
  it('uses the server limits for every field and shows counters on the long ones', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    await screen.findByLabelText('Люблю');
    const byLabel = { 'Как тебя зовут': 'name', Люблю: 'likes', 'Не люблю': 'dislikes', 'ФИО получателя': 'addr_fio',
      Страна: 'addr_country', Город: 'addr_city', Индекс: 'addr_zip', Адрес: 'addr_line', Телефон: 'addr_phone' };
    for (const [text, key] of Object.entries(byLabel)) {
      expect(label(text)).toHaveAttribute('maxlength', String(LIMITS[key]));
    }
    expect(screen.getByText('3 / 1000')).toBeInTheDocument();       // likes = «чай»
    expect(screen.getByText('0 / 1000')).toBeInTheDocument();       // dislikes
    expect(screen.getByText('7 / 300')).toBeInTheDocument();        // address line
    expect(screen.queryByText(/\/ 20$/)).toBeNull();                // no counter on short fields
  });

  it('does not police phone or postcode formats', async () => {
    const api = fakeApi();
    render(<MyCard state={STATE} api={api} />);
    const zip = await screen.findByLabelText('Индекс');
    const phone = label('Телефон');
    for (const el of [zip, phone]) {
      expect(el).not.toHaveAttribute('pattern');
      expect(el).not.toHaveAttribute('required');
    }
    await userEvent.clear(zip);
    await userEvent.type(zip, 'SW1A 1AA');
    await userEvent.clear(phone);
    await userEvent.type(phone, '+44 (0)20 7946 abc');
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));
    expect(api.put).toHaveBeenCalledWith('/api/me', { addr_zip: 'SW1A 1AA', addr_phone: '+44 (0)20 7946 abc' });
  });

  it('says what is still missing for a ready card, from what is typed right now', async () => {
    render(<MyCard state={STATE} api={fakeApi({ ...EMPTY, name: 'Борис', limits: LIMITS, locked: false, ready: false })} />);
    await screen.findByLabelText('Люблю');
    expect(screen.getByText(/осталось: «Люблю» или «Не люблю», ФИО получателя, Страна, Город, Индекс, Адрес, Телефон/)).toBeInTheDocument();
    await userEvent.type(label('Не люблю'), 'лакрица');
    expect(screen.queryByText(/«Люблю» или «Не люблю»,/)).toBeNull();
  });

  it('shows the hint to keep it general', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    expect(await screen.findByText('Пиши общее, без конкретики')).toBeInTheDocument();
  });
});

describe('MyCard: hostile text', () => {
  const evil = '<img src=x onerror=alert(1)>';

  it('shows markup from the server as plain text in every field', async () => {
    const card = Object.fromEntries(Object.keys(LIMITS).map((k) => [k, evil]));
    const { container } = render(<MyCard state={STATE} api={fakeApi({ ...FULL, ...card })} />);
    await screen.findByLabelText('Люблю');
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('[onerror]')).toBeNull();
    for (const name of ['Как тебя зовут', 'Люблю', 'Не люблю', 'Телефон']) expect(label(name)).toHaveValue(evil);
  });

  it('sends typed markup unchanged and still renders it as text after saving', async () => {
    const api = fakeApi();
    const { container } = render(<MyCard state={STATE} api={api} />);
    const likes = await screen.findByLabelText('Люблю');
    await userEvent.clear(likes);
    await userEvent.type(likes, evil, { skipClick: true });
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));
    expect(api.put).toHaveBeenCalledWith('/api/me', { likes: evil });
    await screen.findByText('Сохранено ✓');
    expect(container.querySelector('img')).toBeNull();
    expect(likes).toHaveValue(evil);
  });

  it('keeps hostile strings out of the page when the load fails too', async () => {
    const api = { get: vi.fn(async () => { throw new ApiError(500, evil); }), put: vi.fn() };
    const { container } = render(<MyCard state={STATE} api={api} />);
    expect(await screen.findByText(/Что-то пошло не так/)).toBeInTheDocument();
    expect(container.innerHTML).not.toContain('onerror');
  });
});
