import { useViewportWidth } from '../hooks/useViewportWidth.js';
import { sceneScale } from '../scene.js';

// Two strings of lights across the top. Geometry is computed from the screen
// width and written as SVG attributes (no inline styles); colours, glow and the
// twinkle come from the stylesheet.
const ROWS = [
  { y: 4, sag: 22, segment: 100, offset: 0, bulbs: 3, scale: 1 },
  { y: 30, sag: 15, segment: 76, offset: -34, bulbs: 2, scale: 0.78 },
];
const HEIGHT = 66;

export function garlandGeometry(width, row) {
  const segments = Math.ceil((width - row.offset + 40) / row.segment);
  const wire = [];
  const bulbs = [];
  let x0 = row.offset - 20;
  let index = 0;
  for (let s = 0; s < segments; s += 1) {
    const x1 = x0 + row.segment;
    wire.push(s === 0 ? `M${x0},${row.y}` : '');
    wire.push(`Q${(x0 + x1) / 2},${row.y + 2 * row.sag} ${x1},${row.y}`);
    for (let b = 1; b <= row.bulbs; b += 1) {
      const t = b / (row.bulbs + 1);
      const x = x0 + t * row.segment;
      if (x > -10 && x < width + 10) {
        bulbs.push({ x, y: row.y + 4 * row.sag * t * (1 - t), index });
      }
      index += 1;
    }
    x0 = x1;
  }
  return { d: wire.join(''), bulbs };
}

function Bulb({ x, y, index, scale }) {
  return (
    <g transform={`translate(${x.toFixed(1)} ${y.toFixed(1)}) scale(${scale})`}
      className={`bulb c${index % 4} p${index % 6}`}>
      <circle className="glow" cy="13" r="21" fill={`url(#glow${index % 4})`} />
      <rect className="socket" x="-2.6" y="-1" width="5.2" height="6" rx="1.2" />
      <path className="body" d="M0,4C-7.5,6 -8,17 0,19.5C8,17 7.5,6 0,4Z" />
      <ellipse className="shine" cx="-2.4" cy="10" rx="1.5" ry="3.2" />
    </g>
  );
}

export default function Garland() {
  const screen = useViewportWidth();
  const k = sceneScale(screen).garland;
  const width = screen / k;                       // drawn in phone units, scaled up by k
  return (
    <svg className="garland" width={screen} height={Math.round(HEIGHT * k)} viewBox={`0 0 ${width} ${HEIGHT}`}
      aria-hidden="true" focusable="false">
      <defs>
        {[0, 1, 2, 3].map((i) => (
          <radialGradient key={i} id={`glow${i}`}>
            <stop offset="0" className={`gs gs${i}`} stopOpacity="0.85" />
            <stop offset="1" className={`gs gs${i}`} stopOpacity="0" />
          </radialGradient>
        ))}
      </defs>
      {ROWS.map((row, r) => {
        const { d, bulbs } = garlandGeometry(width, row);
        return (
          <g key={r} className={`row row${r}`}>
            <path className="wire" d={d} fill="none" />
            {bulbs.map((b) => (
              <Bulb key={b.index} {...b} scale={row.scale} />
            ))}
          </g>
        );
      })}
    </svg>
  );
}
