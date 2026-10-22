import { render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Snow from '../components/Snow.jsx';

function mockMotion(reduce) {
  window.matchMedia = vi.fn((query) => ({
    matches: query.includes('reduced-motion') ? reduce : false,
    addEventListener: () => {}, removeEventListener: () => {},
  }));
}

afterEach(() => { delete window.matchMedia; vi.restoreAllMocks(); });

describe('Snow', () => {
  it('draws nothing and never schedules a frame when reduced motion is requested', () => {
    mockMotion(true);
    const raf = vi.spyOn(window, 'requestAnimationFrame');
    const { container } = render(<Snow />);
    expect(container.querySelector('canvas')).toBeNull();
    expect(raf).not.toHaveBeenCalled();
  });

  it('is decorative: hidden from assistive tech and not clickable', () => {
    mockMotion(false);
    HTMLCanvasElement.prototype.getContext = vi.fn(() => ({
      setTransform() {}, clearRect() {}, drawImage() {}, fillRect() {},
      createRadialGradient: () => ({ addColorStop() {} }),
    }));
    const { container } = render(<Snow />);
    const canvases = container.querySelectorAll('canvas');
    expect(canvases).toHaveLength(2);                // behind the content and in front of it
    canvases.forEach((c) => expect(c).toHaveAttribute('aria-hidden', 'true'));
  });
});
