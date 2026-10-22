// Design kit for local work (dev server only, ?kit=1): buttons and the
// scoreboard. Not part of the production build.
import Garland from './components/Garland.jsx';
import Sky from './components/Sky.jsx';
import Snow from './components/Snow.jsx';
import Trees from './components/Trees.jsx';
import Countdown from './components/Countdown.jsx';

export default function Kit() {
  const target = new Date(Date.now() + ((2 * 24 + 4) * 60 + 17) * 60000).toISOString();
  return (
    <div className="app">
      <Sky /><Trees /><Snow /><Garland />
      <header className="top"><h1 className="display">Зимний обмен</h1></header>
      <main className="content">
        <section className="panel cap">
          <h2 className="display section-title">Кнопки</h2>
          <p>
            <button type="button" className="btn">Отправил подарок</button>
          </p>
          <button type="button" className="btn ghost">Скопировать</button>
        </section>
        <Countdown serverNow={new Date().toISOString()} target={target} />
      </main>
    </div>
  );
}
