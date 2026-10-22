// Design kit for local work (dev server only, ?kit=1): font candidates, buttons,
// the scoreboard and a card with its snow cap. Not part of the production build.
import '@fontsource/underdog/latin-400.css';
import '@fontsource/underdog/cyrillic-400.css';
import '@fontsource/golos-text/latin-400.css';
import '@fontsource/golos-text/cyrillic-400.css';
import '@fontsource/golos-text/latin-600.css';
import '@fontsource/golos-text/cyrillic-600.css';
import Garland from './components/Garland.jsx';
import Sky from './components/Sky.jsx';
import Snow from './components/Snow.jsx';
import Trees from './components/Trees.jsx';
import Countdown from './components/Countdown.jsx';

const PAIRS = [
  { id: 'p1', head: "'Marck Script'", body: "'Nunito'", name: 'Marck Script + Nunito' },
  { id: 'p2', head: "'Philosopher'", body: "'Lora'", name: 'Philosopher + Lora' },
  { id: 'p3', head: "'Underdog'", body: "'Golos Text'", name: 'Underdog + Golos Text' },
];

export default function Kit() {
  const target = new Date(Date.now() + ((2 * 24 + 4) * 60 + 17) * 60000).toISOString();
  return (
    <div className="app">
      <Sky /><Trees /><Snow /><Garland />
      <header className="top"><h1 className="display">Зимний обмен</h1></header>
      <main className="content">
        {PAIRS.map((p) => (
          <section key={p.id} className={`panel cap specimen ${p.id}`}>
            <p className="muted small">{p.name}</p>
            <h2 className={`spec-head ${p.id}-head`}>Жеребьёвка прошла, ёлка ждёт!</h2>
            <p className={`spec-body ${p.id}-body`}>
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
