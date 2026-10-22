import { useEffect, useRef, useState } from 'react';
import { media, REDUCED_MOTION } from '../media.js';

// Snow in three depths: tiny far flakes and medium ones behind the content, and a
// few big blurred ones in front (faint, so text stays readable). Flakes are
// pre-rendered sprites, so a frame is ~100 cheap drawImage calls. Off for reduced
// motion, paused while the tab is hidden.
const LAYERS = [
  { key: 'far', radius: [1.1, 2.0], speed: [0.12, 0.3], alpha: 0.5, sway: 0.15, soft: false, front: false },
  { key: 'mid', radius: [2.2, 3.4], speed: [0.3, 0.6], alpha: 0.8, sway: 0.3, soft: false, front: false },
  { key: 'near', radius: [6, 11], speed: [0.8, 1.4], alpha: 0.28, sway: 0.6, soft: true, front: true },
];

function counts(width) {
  return {
    far: Math.min(90, Math.round(width / 7)),
    mid: Math.min(60, Math.round(width / 11)),
    near: width < 700 ? 10 : 16,
  };
}

function makeSprite(rgb, soft) {
  const size = 64;
  const sprite = document.createElement('canvas');
  sprite.width = size;
  sprite.height = size;
  const ctx = sprite.getContext && sprite.getContext('2d');
  if (!ctx) return null;
  const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  g.addColorStop(0, `rgba(${rgb},1)`);
  g.addColorStop(soft ? 0.15 : 0.55, `rgba(${rgb},${soft ? 0.85 : 1})`);
  g.addColorStop(1, `rgba(${rgb},0)`);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  return sprite;
}

const rand = (a, b) => a + Math.random() * (b - a);

export default function Snow() {
  const backRef = useRef(null);
  const frontRef = useRef(null);
  const [enabled, setEnabled] = useState(() => !media(REDUCED_MOTION).matches);

  useEffect(() => {
    const query = media(REDUCED_MOTION);
    const onChange = () => setEnabled(!query.matches);
    query.addEventListener('change', onChange);
    return () => query.removeEventListener('change', onChange);
  }, []);

  useEffect(() => {
    if (!enabled) return undefined;
    const back = backRef.current;
    const front = frontRef.current;
    const backCtx = back && back.getContext && back.getContext('2d');
    const frontCtx = front && front.getContext && front.getContext('2d');
    if (!backCtx || !frontCtx) return undefined;

    let width = 0;
    let height = 0;
    let frame = 0;
    let flakes = [];
    let sprites = {};

    const readColor = () => {
      const rgb = getComputedStyle(document.documentElement).getPropertyValue('--snow-rgb').trim() || '255,255,255';
      sprites = { hard: makeSprite(rgb, false), soft: makeSprite(rgb, true) };
    };
    const spawn = (layer, anywhere) => ({
      layer,
      x: Math.random() * width,
      y: anywhere ? Math.random() * height : -rand(10, 40),
      r: rand(...layer.radius),
      speed: rand(...layer.speed),
      phase: Math.random() * Math.PI * 2,
    });
    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      for (const [canvas, ctx] of [[back, backCtx], [front, frontCtx]]) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      const n = counts(width);
      flakes = LAYERS.flatMap((layer) => Array.from({ length: n[layer.key] }, () => spawn(layer, true)));
    };
    const draw = () => {
      backCtx.clearRect(0, 0, width, height);
      frontCtx.clearRect(0, 0, width, height);
      for (const f of flakes) {
        f.y += f.speed;
        f.phase += 0.012;
        f.x += Math.sin(f.phase) * f.layer.sway;
        if (f.y > height + f.r * 2) Object.assign(f, spawn(f.layer, false));
        const ctx = f.layer.front ? frontCtx : backCtx;
        const sprite = f.layer.soft ? sprites.soft : sprites.hard;
        if (!sprite) continue;
        ctx.globalAlpha = f.layer.alpha;
        ctx.drawImage(sprite, f.x - f.r, f.y - f.r, f.r * 2, f.r * 2);
      }
      frame = requestAnimationFrame(draw);
    };
    const onVisibility = () => {
      cancelAnimationFrame(frame);
      if (!document.hidden) frame = requestAnimationFrame(draw);
    };

    readColor();
    resize();
    frame = requestAnimationFrame(draw);
    const scheme = media('(prefers-color-scheme: dark)');
    window.addEventListener('resize', resize);
    document.addEventListener('visibilitychange', onVisibility);
    scheme.addEventListener('change', readColor);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener('resize', resize);
      document.removeEventListener('visibilitychange', onVisibility);
      scheme.removeEventListener('change', readColor);
    };
  }, [enabled]);

  if (!enabled) return null;
  return (
    <>
      <canvas ref={backRef} className="snow snow-back" aria-hidden="true" />
      <canvas ref={frontRef} className="snow snow-front" aria-hidden="true" />
    </>
  );
}
