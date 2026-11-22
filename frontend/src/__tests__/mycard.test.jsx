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
const label = (text) => screen.getByRole('textbox', { name: text });
const pencil = (what) => screen.getByRole('button', { name: `Изменить: ${what}` });
const edit = async (what) => { await userEvent.click(pencil(what)); };
const within = (what) => screen.getByRole('region', { name: what });
const saveBtn = () => screen.getByRole('button', { name: 'Сохранить' });
const ADDRESS = 'Адрес получателя';

describe('MyCard: view', () => {
  it('shows the card as plain values with a pencil on every point and no form', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    await screen.findByText('Борис');
    expect(screen.getByText('чай')).toBeInTheDocument();
    expect(screen.getByText('не заполнено')).toBeInTheDocument();          // dislikes is empty
    for (const what of ['Как тебя зовут', 'Люблю', 'Не люблю', ADDRESS]) expect(pencil(what)).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Сохранить' })).toBeNull();
    expect(screen.getAllByRole('button', { name: /^Изменить: / })).toHaveLength(4);   // the address is ONE block
  });

  it('shows the whole address in one block', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    await screen.findByText('Борис');
    const block = within(ADDRESS);
    for (const text of ['Имя Фамилия', 'Страна', 'Город', '000', 'Улица 1', '+0']) {
      expect(block).toHaveTextContent(text);
    }
  });
});

describe('MyCard: saving one point', () => {
  it('opens only that point, sends only what changed, says so on that point and leaves the rest alone', async () => {
    const api = fakeApi();
    render(<MyCard state={STATE} api={api} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    const likes = label('Люблю');
    expect(screen.getAllByRole('textbox')).toHaveLength(1);                   // the others stay in view
    expect(saveBtn()).toBeDisabled();
    await userEvent.clear(likes);
    await userEvent.type(likes, 'какао');
    await userEvent.click(saveBtn());
    expect(api.put).toHaveBeenCalledTimes(1);
    expect(api.put).toHaveBeenCalledWith('/api/me', { likes: 'какао' });
    expect(await within('Люблю').querySelector('.status')).toHaveTextContent('Сохранено ✓');
    expect(screen.queryByRole('textbox')).toBeNull();                          // back to viewing
    expect(screen.getByText('какао')).toBeInTheDocument();
    expect(within('Как тебя зовут')).toHaveTextContent('Борис');               // untouched
    expect(within('Не люблю').querySelector('.status')).toBeEmptyDOMElement();
  });

  it('can have two points open at once; each saves only its own fields', async () => {
    const api = fakeApi();
    render(<MyCard state={STATE} api={api} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    await edit('Не люблю');
    await userEvent.type(label('Не люблю'), 'лакрица');
    await userEvent.type(label('Люблю'), '!');
    await userEvent.click(within('Не люблю').querySelector('button[type=submit]'));
    expect(api.put).toHaveBeenLastCalledWith('/api/me', { dislikes: 'лакрица' });
    await screen.findByText('лакрица');
    expect(label('Люблю')).toHaveValue('чай!');                                // the other draft survives
  });

  it('shows the saving state on that point and locks its fields while the request runs', async () => {
    let finish;
    const api = fakeApi(FULL, () => new Promise((resolve) => { finish = () => resolve({ ...FULL, likes: 'чайx' }); }));
    render(<MyCard state={STATE} api={api} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    await userEvent.type(label('Люблю'), 'x');
    await userEvent.click(saveBtn());
    expect(screen.getByRole('button', { name: 'Сохраняем…' })).toBeDisabled();
    expect(label('Люблю')).toHaveAttribute('readonly');
    expect(screen.getByRole('button', { name: 'Отмена' })).toBeDisabled();
    finish();
    expect(await screen.findByText('Сохранено ✓')).toBeInTheDocument();
  });

  it('keeps what was typed and explains in plain words when saving fails, and can retry', async () => {
    const api = fakeApi(FULL, async () => { throw new ApiError(0, 'network'); });
    render(<MyCard state={STATE} api={api} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    const likes = label('Люблю');
    await userEvent.type(likes, '!');
    await userEvent.click(saveBtn());
    expect(await screen.findByText(/Нет связи/)).toBeInTheDocument();
    expect(label('Люблю')).toHaveValue('чай!');
    expect(saveBtn()).toBeEnabled();
  });

  it('never shows server error codes', async () => {
    const api = fakeApi(FULL, async () => { throw new ApiError(500, 'db_exploded_4242'); });
    render(<MyCard state={STATE} api={api} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    await userEvent.type(label('Люблю'), '!');
    await userEvent.click(saveBtn());
    expect(await screen.findByText(/Что-то пошло не так/)).toBeInTheDocument();
    expect(screen.queryByText(/4242|exploded/)).toBeNull();
  });

  it('the address is edited as a block: all its fields open together, only changed ones are sent', async () => {
    const api = fakeApi();
    render(<MyCard state={STATE} api={api} />);
    await screen.findByText('Борис');
    await edit(ADDRESS);
    expect(screen.getAllByRole('textbox')).toHaveLength(6);
    const zip = label('Индекс');
    const phone = label('Телефон');
    for (const el of [zip, phone]) {                                          // formats are not policed
      expect(el).not.toHaveAttribute('pattern');
      expect(el).not.toHaveAttribute('required');
    }
    await userEvent.clear(zip);
    await userEvent.type(zip, 'SW1A 1AA');
    await userEvent.clear(phone);
    await userEvent.type(phone, '+44 (0)20 7946 abc');
    await userEvent.click(saveBtn());
    expect(api.put).toHaveBeenCalledTimes(1);
    expect(api.put).toHaveBeenCalledWith('/api/me', { addr_zip: 'SW1A 1AA', addr_phone: '+44 (0)20 7946 abc' });
    await screen.findByText('Сохранено ✓');
    expect(within(ADDRESS)).toHaveTextContent('SW1A 1AA');
  });

  it('sends typed markup unchanged and still shows it as text', async () => {
    const evil = '<img src=x onerror=alert(1)>';
    const api = fakeApi();
    const { container } = render(<MyCard state={STATE} api={api} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    const likes = label('Люблю');
    await userEvent.clear(likes);
    await userEvent.type(likes, evil, { skipClick: true });
    await userEvent.click(saveBtn());
    expect(api.put).toHaveBeenCalledWith('/api/me', { likes: evil });
    await screen.findByText('Сохранено ✓');
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByText(evil)).toBeInTheDocument();
  });
});

describe('MyCard: cancel', () => {
  it('drops the draft and shows the saved value again, without calling the server', async () => {
    const api = fakeApi();
    render(<MyCard state={STATE} api={api} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    await userEvent.type(label('Люблю'), ' и кофе');
    await userEvent.click(screen.getByRole('button', { name: 'Отмена' }));
    expect(api.put).not.toHaveBeenCalled();
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(screen.getByText('чай')).toBeInTheDocument();
    await edit('Люблю');
    expect(label('Люблю')).toHaveValue('чай');                                 // a fresh draft, not the old one
  });

  it('Escape cancels the point that is open', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    await userEvent.type(label('Люблю'), '!');
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(screen.getByText('чай')).toBeInTheDocument();
  });
});

describe('MyCard: locked', () => {
  it('has no pencils from the start, shows a lock on each point and the lock date', async () => {
    render(<MyCard state={STATE} api={fakeApi({ ...FULL, locked: true })} />);
    await screen.findByText('Борис');
    expect(screen.getByText('🔒 Карточки закрыты')).toBeInTheDocument();
    expect(screen.getByText(new RegExp(formatMoment(STATE.lock_at).replace(/[()+]/g, '\\$&')))).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Изменить: / })).toBeNull();
    expect(screen.getAllByRole('img', { name: 'Закрыто' })).toHaveLength(4);
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Сохранить' })).toBeNull();
    expect(screen.getByText('чай')).toBeInTheDocument();                       // still readable
  });

  it('turns read-only and explains when the server answers 423, without losing what was typed', async () => {
    const api = fakeApi(FULL, async () => { throw new ApiError(423, 'profiles_locked'); });
    render(<MyCard state={STATE} api={api} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    await userEvent.type(label('Люблю'), '!');
    await userEvent.click(saveBtn());
    expect(await screen.findByText('🔒 Карточки закрыты')).toBeInTheDocument();
    expect(within('Люблю')).toHaveTextContent(/Карточки уже закрыты/);
    expect(label('Люблю')).toHaveAttribute('readonly');
    expect(label('Люблю')).toHaveValue('чай!');
    expect(screen.queryByRole('button', { name: 'Сохранить' })).toBeNull();
    expect(screen.queryByRole('button', { name: /^Изменить: / })).toBeNull();  // every other pencil is gone too
    await userEvent.click(screen.getByRole('button', { name: 'Отмена' }));
    expect(screen.getByText('чай')).toBeInTheDocument();
  });

  it('formats the lock moment in the site zone and names it', () => {
    expect(formatMoment('2026-12-02T12:00:00Z')).toMatch(/2 декабря 2026.*15:00 МСК/);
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

  it('asks the browser before closing or reloading only while a point has unsaved edits', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    expect(warned()).toBe(false);                                              // opened, nothing typed
    await userEvent.type(label('Люблю'), '!');
    expect(warned()).toBe(true);
    await userEvent.click(saveBtn());
    await screen.findByText('Сохранено ✓');
    expect(warned()).toBe(false);
  });

  it('is not dirty after typing and deleting the same thing, or after cancel', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    await screen.findByText('Борис');
    await edit('Люблю');
    await userEvent.type(label('Люблю'), 'ab');
    await userEvent.type(label('Люблю'), '{Backspace}{Backspace}');
    expect(warned()).toBe(false);
    expect(saveBtn()).toBeDisabled();
    await userEvent.type(label('Люблю'), 'z');
    expect(warned()).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: 'Отмена' }));
    expect(warned()).toBe(false);
  });

  it('stops other tabs from losing edits: stay keeps them, leave drops them', async () => {
    render(<App api={fakeApi()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Карточка' }));
    await screen.findByText('Борис');
    await edit('Люблю');
    await userEvent.type(label('Люблю'), '!');

    await userEvent.click(screen.getByRole('button', { name: 'Главная' }));
    expect(screen.getByRole('dialog')).toHaveTextContent('Есть несохранённые правки');
    await userEvent.click(screen.getByRole('button', { name: 'Остаться' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(label('Люблю')).toHaveValue('чай!');

    await userEvent.click(screen.getByRole('button', { name: 'Главная' }));
    await userEvent.click(screen.getByRole('button', { name: 'Уйти без сохранения' }));
    await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Люблю' })).toBeNull());
    expect(screen.getByRole('heading', { name: 'Сбор карточек' })).toBeInTheDocument();
  });

  it('lets you switch tabs freely when nothing changed, even with a point open', async () => {
    render(<App api={fakeApi()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Карточка' }));
    await screen.findByText('Борис');
    await edit('Люблю');
    await userEvent.click(screen.getByRole('button', { name: 'Главная' }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('Escape in the dialog means stay', async () => {
    render(<App api={fakeApi()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Карточка' }));
    await screen.findByText('Борис');
    await edit('Люблю');
    await userEvent.type(label('Люблю'), '!');
    await userEvent.click(screen.getByRole('button', { name: 'Главная' }));
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(label('Люблю')).toHaveValue('чай!');
  });
});

describe('MyCard: limits and readiness', () => {
  it('uses the server limits for every field and shows counters on the long ones', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    await screen.findByText('Борис');
    await edit('Как тебя зовут');
    await edit('Люблю');
    await edit('Не люблю');
    await edit(ADDRESS);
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

  it('says what is still missing for a ready card, from what is saved', async () => {
    render(<MyCard state={STATE} api={fakeApi({ ...EMPTY, name: 'Борис', limits: LIMITS, locked: false, ready: false })} />);
    await screen.findByText('Борис');
    expect(screen.getByText(/осталось: «Люблю» или «Не люблю», ФИО получателя, Страна, Город, Индекс, Адрес, Телефон/)).toBeInTheDocument();
  });

  it('turns ready after a save that completes the card', async () => {
    const card = { ...EMPTY, name: 'Борис', addr_fio: 'a', addr_country: 'b', addr_city: 'c', addr_zip: 'd', addr_line: 'e',
      addr_phone: 'f', limits: LIMITS, locked: false, ready: false };
    render(<MyCard state={STATE} api={fakeApi(card)} />);
    await screen.findByText('Борис');
    expect(screen.getByText(/осталось: «Люблю» или «Не люблю»\./)).toBeInTheDocument();
    await edit('Не люблю');
    await userEvent.type(label('Не люблю'), 'лакрица');
    await userEvent.click(saveBtn());
    expect(await screen.findByText('Карточка готова: Санта в курсе ✓')).toBeInTheDocument();
  });

  it('shows the hint to keep it general', async () => {
    render(<MyCard state={STATE} api={fakeApi()} />);
    expect(await screen.findByText('Пиши общее, без конкретики')).toBeInTheDocument();
  });
});

describe('MyCard: hostile text', () => {
  const evil = '<img src=x onerror=alert(1)>';

  it('shows markup from the server as plain text in every point', async () => {
    const card = Object.fromEntries(Object.keys(LIMITS).map((k) => [k, evil]));
    const { container } = render(<MyCard state={STATE} api={fakeApi({ ...FULL, ...card })} />);
    await screen.findAllByText(evil);
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('[onerror]')).toBeNull();
    expect(screen.getAllByText(evil)).toHaveLength(9);
    await edit('Люблю');
    expect(label('Люблю')).toHaveValue(evil);
    expect(container.querySelector('img')).toBeNull();
  });

  it('keeps hostile strings out of the page when the load fails too', async () => {
    const api = { get: vi.fn(async () => { throw new ApiError(500, evil); }), put: vi.fn() };
    const { container } = render(<MyCard state={STATE} api={api} />);
    expect(await screen.findByText(/Что-то пошло не так/)).toBeInTheDocument();
    expect(container.innerHTML).not.toContain('onerror');
  });
});
