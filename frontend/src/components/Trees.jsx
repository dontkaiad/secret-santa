import { useViewportWidth } from '../hooks/useViewportWidth.js';
import { sceneScale } from '../scene.js';

// A row of fir silhouettes standing on the tab bar. Heights come from a fixed
// formula, so the skyline is the same on every render.
const HEIGHT = 120;

function tree(x, base, h, w) {
  const tiers = 3;
  const right = [];
  const left = [];
  for (let i = 1; i <= tiers; i += 1) {
    const y = base - h + (h * i) / tiers - (i === tiers ? h / 6 : 0);
    const hw = (w / 2) * (i / tiers) + 2;
    right.push(`L${x + hw},${y}L${x + hw * 0.4},${y}`);
    left.unshift(`L${x - hw * 0.4},${y}L${x - hw},${y}`);
  }
  return `M${x},${base - h}${right.join('')}L${x + 3},${base}L${x - 3},${base}${left.join('')}Z`;
}

function row(width, step, offset, minH, spread, w) {
  const out = [];
  for (let i = 0, x = offset; x < width + step; i += 1, x += step) {
    const h = minH + Math.abs(Math.sin(i * 12.9898 + offset)) * spread;
    out.push(tree(x, HEIGHT, h, w));
  }
  return out.join('');
}

export default function Trees() {
  const screen = useViewportWidth();
  const k = sceneScale(screen).trees;
  const width = screen / k;                       // drawn in phone units, scaled up by k
  return (
    <svg className="trees" width={screen} height={Math.round(HEIGHT * k)} viewBox={`0 0 ${width} ${HEIGHT}`}
      preserveAspectRatio="xMidYMax slice" aria-hidden="true" focusable="false">
      <path className="far" d={row(width, 46, 8, 52, 34, 34)} />
      <path className="near" d={row(width, 74, -6, 62, 40, 46)} />
    </svg>
  );
}
