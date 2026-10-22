import Countdown from '../components/Countdown.jsx';
import ParticipantList from '../components/ParticipantList.jsx';
import PhaseBanner from '../components/PhaseBanner.jsx';
import { TEXT } from '../text.js';

export default function Home({ state }) {
  const people = state.participants || [];
  const ready = people.filter((p) => p.ready).length;
  return (
    <>
      <PhaseBanner phase={state.phase} />
      {state.draw_at && state.phase !== 'drawn' ? (
        <Countdown serverNow={state.now} target={state.draw_at} />
      ) : null}
      <section className="panel cap">
        <h2 className="display section-title">{TEXT.home.whoPlays}</h2>
        <p className="muted small">{TEXT.home.readyCount(ready, people.length)}</p>
        <ParticipantList participants={people} />
      </section>
    </>
  );
}
