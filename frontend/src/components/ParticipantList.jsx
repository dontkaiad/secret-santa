import { TEXT } from '../text.js';

// Names come from the server and are rendered as plain text only. Each person is a
// window: lit when the card is ready (the look is all in the stylesheet).
export default function ParticipantList({ participants }) {
  return (
    <ul className="people">
      {participants.map((p, i) => (
        <li key={i} className={`person${p.ready ? ' ready' : ''}${p.is_me ? ' mine' : ''}`}>
          <span className="avatar" aria-hidden="true">{(p.name || '?').trim().charAt(0).toUpperCase()}</span>
          <span className="who">
            {p.name}
            {p.is_me ? <em className="me">{TEXT.home.me}</em> : null}
          </span>
          <span className="chip">{p.ready ? TEXT.home.ready : TEXT.home.notReady}</span>
        </li>
      ))}
    </ul>
  );
}
