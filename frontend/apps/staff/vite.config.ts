import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

import { cspCompatible } from '../../tools/csp-compatible.mjs';
import { securityPreview } from '../../tools/security-preview.mjs';

// Same-origin in development: the browser talks to Vite, which forwards API and auth calls to Django. The Host
// header is kept so Django's CSRF origin check sees the page's own origin.
const api = process.env.NS_API_ORIGIN ?? 'http://127.0.0.1:8001';
const proxy = { '/api': { target: api }, '/_allauth': { target: api } };

export default defineConfig({
  plugins: [react(), tailwindcss(), securityPreview(), cspCompatible()],
  server: { proxy },
  preview: { proxy },
  build: { sourcemap: true },
  test: { environment: 'jsdom', setupFiles: ['./src/test-setup.ts'] },
});
