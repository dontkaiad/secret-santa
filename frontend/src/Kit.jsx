// Design kit for local work (dev server only, ?kit=1): heading font candidates,
// buttons and the scoreboard. Not part of the production build.
import '@fontsource/lobster/latin-400.css';
import '@fontsource/lobster/cyrillic-400.css';
import '@fontsource/ruslan-display/latin-400.css';
import '@fontsource/ruslan-display/cyrillic-400.css';
import '@fontsource/pacifico/latin-400.css';
import '@fontsource/pacifico/cyrillic-400.css';
import '@fontsource/pangolin/latin-400.css';
import '@fontsource/pangolin/cyrillic-400.css';
import Garland from './components/Garland.jsx';
import Sky from './components/Sky.jsx';
import Snow from './components/Snow.jsx';
import Trees from './components/Trees.jsx';
import Countdown from './components/Countdown.jsx';

const CANDIDATES = [
  { id: 'f1', name: 'Lobster' },
  { id: 'f2', name: 'Pacifico' },
  { id: 'f3', name: 'Ruslan Display' },
  { id: 'f4', name: 'Pangolin' },
  { id: 'f0', name: 'Philosopher (сейчас)' },
];

export default function Kit() {
  const target = new Date(Date.now() + ((2 * 24 + 4) * 60 + 17) * 60000).toISOString();
  return (
    <div className="app">
      <Sky /><Trees /><Snow /><Garland />
      <header className="top"><h1 className="display">Зимний обмен</h1></header>
      <main className="content">
        {CANDIDATES.map((c) => (
          <section key={c.id} className="panel cap">
            <p className="muted small">{c.name}</p>
            <h2 className={`spec-head ${c.id}`}>Жеребьёвка прошла, ёлка ждёт!</h2>
            <h3 className={`spec-sub ${c.id}`}>Сбор карточек · Кто играет · Подопечный</h3>
            <p className="spec-body">
              Съешь ещё этих мягких французских булок, да выпей чаю. Подарок для тайного
              Санты: ёжик, шарф, №7 и «Щелкунчик» — 1 500 ₽, до 25 декабря.
            </p>
          </section>
        ))}
        <section className="panel cap">
          <button type="button" className="btn">Отправил подарок</button>{' '}
          <button type="button" className="btn ghost">Скопировать</button>
        </section>
        <Countdown serverNow={new Date().toISOString()} target={target} />
      </main>
    </div>
  );
}
