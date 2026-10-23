import { act, fireEvent, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import CursorTrail, { MAX_PARTICLES } from '../components/CursorTrail.jsx';
import { DESKTOP_MIN, sceneScale } from '../scene.js';

function mockMedia({ fine, reduce }) {
  window.matchMedia = vi.fn((query) => ({
    matches: query.includes('reduced-motion') ? reduce : fine,
    addEventListener: () => {}, removeEventListener: () => {},
  }));
}
const fakeContext = () => ({
  setTransform() {}, clearRect: vi.fn(), drawImage: vi.fn(), fillRect() {},
  createRadialGradient: () => ({ addColorStop() {} }),
});

// jsdom has no PointerEvent; a minimal one that keeps pointerType.
class FakePointerEvent extends MouseEvent {
  constructor(type, init = {}) { super(type, init); this.pointerType = init.pointerType; }
}
window.PointerEvent = FakePointerEvent;

let ctx;
beforeEach(() => {
  ctx = fakeContext();
  HTMLCanvasElement.prototype.getContext = vi.fn(() => ctx);
});
afterEach(() => { delete window.matchMedia; vi.restoreAllMocks(); });

const move = (x, y) => fireEvent.pointerMove(window, { clientX: x, clientY: y, pointerType: 'mouse' });

describe('CursorTrail: when it exists', () => {
  it('creates nothing without a fine hovering pointer (phones, tablets)', () => {
    mockMedia({ fine: false, reduce: false });
    const raf = vi.spyOn(window, 'requestAnimationFrame');
    const { container } = render(<CursorTrail />);
    expect(container.querySelector('canvas')).toBeNull();
    move(10, 10); move(200, 200);
    expect(raf).not.toHaveBeenCalled();
  });

  it('is off for reduced motion', () => {
    mockMedia({ fine: true, reduce: true });
    const { container } = render(<CursorTrail />);
    expect(container.querySelector('canvas')).toBeNull();
  });

  it('is off where matchMedia does not exist at all', () => {
    const { container } = render(<CursorTrail />);
    expect(container.querySelector('canvas')).toBeNull();
  });

  it('is one decorative canvas: hidden from assistive tech, no inline style', () => {
    mockMedia({ fine: true, reduce: false });
    const { container } = render(<CursorTrail />);
    const canvases = container.querySelectorAll('canvas');
    expect(canvases).toHaveLength(1);
    expect(canvases[0]).toHaveAttribute('aria-hidden', 'true');
    expect(canvases[0]).toHaveClass('trail');
    expect(container.querySelectorAll('[style]')).toHaveLength(0);
  });
});

describe('CursorTrail: behaviour', () => {
  beforeEach(() => mockMedia({ fine: true, reduce: false }));

  {
    it('costs nothing until the mouse moves, then animates and stops by itself', () => {
      let queue = [];
      vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => { queue.push(cb); return queue.length; });
      vi.spyOn(window, 'cancelAnimationFrame').mockImplementation(() => {});
      render(<CursorTrail />);
      expect(queue).toHaveLength(0);                                   // idle: no frame loop
      move(100, 100);
      expect(queue).toHaveLength(1);
      let now = 0;
      for (let i = 0; i < 200 && queue.length; i += 1) {               // run frames until the particle dies
        const cb = queue.shift();
        now += 16;
        cb(now);
      }
      expect(queue).toHaveLength(0);                                   // loop ended with no particles
      expect(ctx.drawImage).toHaveBeenCalled();
    });
  }

  it('mixes soft flakes with a few warm sparkles, in the theme colours', () => {
    document.documentElement.style.setProperty('--snow-rgb', '1,2,3');
    document.documentElement.style.setProperty('--spark-rgb', '4,5,6');
    const drawn = [];
    HTMLCanvasElement.prototype.getContext = vi.fn(function getContext() {
      const canvas = this;
      return {
        ...fakeContext(),
        createRadialGradient: () => ({ addColorStop: (_, c) => { canvas.rgb = c.match(/rgba\((\d+,\d+,\d+)/)[1]; } }),
        drawImage: (sprite) => drawn.push(sprite.rgb),
      };
    });
    const queue = [];
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => { queue.push(cb); return queue.length; });
    render(<CursorTrail />);
    const rolls = [0.05, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5];   // the first particle is the rare sparkle
    let i = 0;
    const real = Math.random;
    Math.random = () => rolls[i++ % rolls.length];
    for (let k = 0; k < 6; k += 1) move(k * 40, 10);
    Math.random = real;
    queue.shift()(16);
    document.documentElement.style.removeProperty('--snow-rgb');
    document.documentElement.style.removeProperty('--spark-rgb');
    expect(drawn.filter((c) => c === '4,5,6')).toHaveLength(1);           // one warm sparkle ...
    expect(drawn.filter((c) => c === '1,2,3')).toHaveLength(5);           // ... among snowflakes
  });

  it('ignores touch and pen, and tiny mouse movements', () => {
    const raf = vi.spyOn(window, 'requestAnimationFrame').mockImplementation(() => 1);
    render(<CursorTrail />);
    fireEvent.pointerMove(window, { clientX: 50, clientY: 50, pointerType: 'touch' });
    fireEvent.pointerMove(window, { clientX: 90, clientY: 90, pointerType: 'pen' });
    expect(raf).not.toHaveBeenCalled();
    move(10, 10);
    const calls = raf.mock.calls.length;
    move(12, 12);                                                      // 2.8px: not worth a particle
    expect(raf.mock.calls.length).toBe(calls);
  });

  it('never holds more than its cap of particles', () => {
    let queue = [];
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => { queue.push(cb); return queue.length; });
    render(<CursorTrail />);
    for (let i = 0; i < 500; i += 1) move(i * 20, 10);
    ctx.drawImage.mockClear();
    queue.shift()(16);
    expect(ctx.drawImage.mock.calls.length).toBeLessThanOrEqual(MAX_PARTICLES);
  });

  it('drops everything and stops the loop when the tab is hidden', () => {
    const cancel = vi.spyOn(window, 'cancelAnimationFrame');
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation(() => 7);
    render(<CursorTrail />);
    move(100, 100);
    act(() => { document.dispatchEvent(new Event('visibilitychange')); });
    expect(cancel).toHaveBeenCalledWith(7);
    expect(ctx.clearRect).toHaveBeenCalled();
  });

  it('removes its listeners on unmount', () => {
    const raf = vi.spyOn(window, 'requestAnimationFrame').mockImplementation(() => 1);
    const { unmount } = render(<CursorTrail />);
    unmount();
    move(300, 300);
    expect(raf).not.toHaveBeenCalled();
  });
});

describe('scene scale', () => {
  it('leaves phones and tablets exactly as they were', () => {
    for (const w of [360, 700, DESKTOP_MIN - 1]) expect(sceneScale(w)).toEqual({ trees: 1, garland: 1 });
  });

  it('grows with the screen on desktop, within limits', () => {
    expect(sceneScale(1280).trees).toBeGreaterThan(1.3);
    expect(sceneScale(1920).trees).toBeGreaterThan(sceneScale(1280).trees);
    expect(sceneScale(5000).trees).toBe(2.2);
    expect(sceneScale(1920).garland).toBeLessThan(sceneScale(1920).trees);
  });
});
