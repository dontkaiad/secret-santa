// A string of lights across the top. Pure decoration: colours, droop and the
// twinkle all live in the stylesheet (and the twinkle is off for reduced motion).
const BULBS = 22;

export default function Garland() {
  return (
    <ul className="garland" aria-hidden="true">
      {Array.from({ length: BULBS }, (_, i) => (
        <li key={i} />
      ))}
    </ul>
  );
}
