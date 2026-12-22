import { fileURLToPath } from 'node:url';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}', 'tests/unit/**/*.test.{ts,tsx}'],
    // tests/e2e is Playwright (npm run test:e2e), not Vitest.
    exclude: ['node_modules/**', 'tests/e2e/**', '.next/**'],
    passWithNoTests: true,
  },
});
