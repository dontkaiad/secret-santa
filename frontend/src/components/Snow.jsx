import { useEffect, useRef, useState } from 'react';
import { media, REDUCED_MOTION } from '../media.js';

// Soft falling snow on a canvas behind the content. Off for people who asked
// for reduced motion, and paused while the tab is hidden.
export default function Snow() {
  const canvasRef = useRef(null);
  const [enabled, setEnabled] = useState(() => !media(REDUCED_MOTION).matches);

  useEffect(() => {
    const query = media(REDUCED_MOTION);
    const onChange = () => setEnabled(!query.matches);
    query.addEventListener('change', onChange);
    return () => query.removeEventListener('change', onChange);
  }, []);

  useEffect(() => {
    if (!enabled) return undefined;
    const canvas = canvasRef.current;
    const ctx = canvas && canvas.getContext && canvas.getContext('2d');
    if (!ctx) return undefined;

    let width = 0;
    let height = 0;
    let flakes = [];
    let frame = 0;
    let color = 'rgba(255,255,255,0.6)';

    const readColor = () => {
      const value = getComputedStyle(document.documentElement).getPropertyValue('--snow').trim();
      if (value) color = value;
    };
    const makeFlake = (anywhere) => ({
      x: Math.random() * width,
      y: anywhere ? Math.random() * height : -10,
      r: 1 + Math.random() * 2.2,
      speed: 0.25 + Math.random() * 0.6,
      phase: Math.random() * Math.PI * 2,
      sway: 0.2 + Math.random() * 0.5,
    });
    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const count = Math.max(24, Math.min(60, Math.round(width / 10)));
      flakes = Array.from({ length: count }, () => makeFlake(true));
    };
    const draw = () => {
      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = color;
      for (const f of flakes) {
        f.y += f.speed;
        f.phase += 0.01;
        f.x += Math.sin(f.phase) * f.sway;
        if (f.y > height + 10) Object.assign(f, makeFlake(false));
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        ctx.fill();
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
  return <canvas ref={canvasRef} className="snow" aria-hidden="true" />;
}
