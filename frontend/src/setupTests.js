import '@testing-library/jest-dom/vitest';

// jsdom has no canvas; the snow component copes with a missing 2D context.
HTMLCanvasElement.prototype.getContext = () => null;
