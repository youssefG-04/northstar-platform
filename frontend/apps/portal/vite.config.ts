import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

import { cspCompatible } from '../../tools/csp-compatible.mjs';
import { securityPreview } from '../../tools/security-preview.mjs';

// The client portal (S1.9): its own site and bundle (FRONTEND_ARCHITECTURE §1), on the same API. Same-origin in
// development: Vite forwards API and auth calls to Django with the page's Host, for Django's CSRF origin check.
const api = process.env.NS_API_ORIGIN ?? 'http://127.0.0.1:8001';
const proxy = { '/api': { target: api }, '/_allauth': { target: api } };

export default defineConfig({
  plugins: [react(), tailwindcss(), securityPreview(), cspCompatible()],
  server: { port: 5174, proxy },
  preview: { proxy },
  build: { sourcemap: true },
  test: { environment: 'jsdom', setupFiles: ['./src/test-setup.ts'] },
});
