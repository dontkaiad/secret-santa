import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// For screenshots and local work: `DEMO_USER=1002 npm run dev` proxies /api to the
// backend and adds the header the "dev" auth adapter trusts. Nothing of this
// reaches the production build.
const demoUser = process.env.DEMO_USER;

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: process.env.API_URL || 'http://127.0.0.1:8000',
        headers: demoUser ? { 'x-user-id': demoUser } : {},
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/setupTests.js'],
    globals: true,
  },
});
