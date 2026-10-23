// The scenery (lights, firs) is drawn for a phone. On a wide screen it is scaled
// up so it keeps its proportions instead of shrinking to a thin strip.
export const DESKTOP_MIN = 1024;

export function sceneScale(width) {
  if (width < DESKTOP_MIN) return { trees: 1, garland: 1 };
  const trees = Math.min(2.2, Math.max(1.4, width / 900));
  return { trees, garland: 1 + (trees - 1) * 0.6 };
}
