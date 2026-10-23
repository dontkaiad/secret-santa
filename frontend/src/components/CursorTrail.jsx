import { useEffect, useRef, useState } from 'react';
import { media, REDUCED_MOTION } from '../media.js';

// A light trail behind the mouse pointer. Only for a real mouse (hover + fine
// pointer): on a phone nothing is created at all. Off for reduced motion. One
// canvas under the text, no pointer events. The loop runs only while there are
// particles alive, so an idle page costs nothing; it stops in a hidden tab.
export const FINE_POINTER = '(hover: hover) and (pointer: fine)';
export const DEFAULT_VARIANT = 'snow';
export const MAX_PARTICLES = 48;
const STEP = 10;                  // px of mouse travel per new particle

const VARIANTS = {
  // soft snowflakes that drift down and fade
  snow: {
    rgbVar: '--snow-rgb', fallback: '255,255,255', additive: false,
    life: [1100, 1800], radius: [3, 7], alpha: 0.9,
    make: () => ({ vx: (Math.random() - 0.5) * 0.5, vy: 0.25 + Math.random() * 0.5, sway: Math.random() * 6.28 }),
    step: (p, dt) => {
      p.sway += 0.004 * dt;
      p.x += (p.vx + Math.sin(p.sway) * 0.25) * (dt / 16);
      p.y += p.vy * (dt / 16);
    },
    size: (p, t) => p.r * (1 - 0.25 * t),
  },
  // warm sparks that fly out a little, fall and burn out
  sparks: {
    rgbVar: '--spark-rgb', fallback: '255,214,130', additive: true,
    life: [650, 1100], radius: [2.4, 5.5], alpha: 1,
    make: () => {
      const angle = Math.random() * Math.PI * 2;
      const speed = 0.4 + Math.random() * 1.1;
      return { vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed - 0.3 };
    },
    step: (p, dt) => {
      p.x += p.vx * (dt / 16);
      p.y += p.vy * (dt / 16);
      p.vy += 0.035 * (dt / 16);
      p.vx *= 0.985;
    },
    size: (p, t) => p.r * (1 - 0.7 * t),
  },
};

const rand = (a, b) => a + Math.random() * (b - a);

function makeSprite(rgb) {
  const size = 48;
  const sprite = document.createElement('canvas');
  sprite.width = size;
  sprite.height = size;
  const ctx = sprite.getContext && sprite.getContext('2d');
  if (!ctx) return null;
  const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  g.addColorStop(0, `rgba(${rgb},1)`);
  g.addColorStop(0.35, `rgba(${rgb},0.8)`);
  g.addColorStop(1, `rgba(${rgb},0)`);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  return sprite;
}

function useEnabled() {
  const read = () => media(FINE_POINTER).matches && !media(REDUCED_MOTION).matches;
  const [enabled, setEnabled] = useState(read);
  useEffect(() => {
    const queries = [media(FINE_POINTER), media(REDUCED_MOTION)];
    const onChange = () => setEnabled(read());
    queries.forEach((q) => q.addEventListener('change', onChange));
    return () => queries.forEach((q) => q.removeEventListener('change', onChange));
  }, []);
  return enabled;
}

export default function CursorTrail({ variant = DEFAULT_VARIANT }) {
  const canvasRef = useRef(null);
  const enabled = useEnabled();

  useEffect(() => {
    if (!enabled) return undefined;
    const canvas = canvasRef.current;
    const ctx = canvas && canvas.getContext && canvas.getContext('2d');
    const spec = VARIANTS[variant] || VARIANTS[DEFAULT_VARIANT];
    if (!ctx) return undefined;

    let width = 0;
    let height = 0;
    let frame = 0;
    let last = 0;
    let particles = [];
    let from = null;                               // where the last particle was dropped
    const rgb = getComputedStyle(document.documentElement).getPropertyValue(spec.rgbVar).trim() || spec.fallback;
    const sprite = makeSprite(rgb);

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const draw = (now) => {
      const dt = Math.max(0, Math.min(now - last, 50));   // the first frame's timestamp can precede `last`
      last = now;
      ctx.clearRect(0, 0, width, height);
      ctx.globalCompositeOperation = spec.additive ? 'lighter' : 'source-over';
      particles = particles.filter((p) => {
        p.age += dt;
        if (p.age >= p.life) return false;
        spec.step(p, dt);
        const t = p.age / p.life;
        const r = spec.size(p, t);
        ctx.globalAlpha = spec.alpha * (1 - t);
        if (sprite) ctx.drawImage(sprite, p.x - r, p.y - r, r * 2, r * 2);
        return true;
      });
      frame = particles.length ? requestAnimationFrame(draw) : 0;
      if (!frame) ctx.clearRect(0, 0, width, height);
    };
    const wake = () => {
      if (!frame && !document.hidden) {
        last = performance.now();
        frame = requestAnimationFrame(draw);
      }
    };

    const onMove = (event) => {
      if (event.pointerType !== 'mouse') return;
      const { clientX: x, clientY: y } = event;
      if (from && Math.hypot(x - from.x, y - from.y) < STEP) return;
      from = { x, y };
      if (particles.length >= MAX_PARTICLES) particles.shift();
      particles.push({ x, y, age: 0, life: rand(...spec.life), r: rand(...spec.radius), ...spec.make() });
      wake();
    };
    const onLeave = () => { from = null; };
    const onVisibility = () => {
      cancelAnimationFrame(frame);
      frame = 0;
      particles = [];
      from = null;
      ctx.clearRect(0, 0, width, height);
    };

    resize();
    window.addEventListener('pointermove', onMove, { passive: true });
    document.addEventListener('pointerleave', onLeave);
    window.addEventListener('resize', resize);
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener('pointermove', onMove);
      document.removeEventListener('pointerleave', onLeave);
      window.removeEventListener('resize', resize);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [enabled, variant]);

  if (!enabled) return null;
  return <canvas ref={canvasRef} className="trail" aria-hidden="true" />;
}
