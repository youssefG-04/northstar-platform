// `vite preview` with the apps' security headers (tools/security-headers.mjs), and a collector for the browser's
// violation reports: when NS_CSP_REPORT_FILE is set (the browser tests), each report is appended to it, and the test
// run fails if any arrived (e2e/support/global-teardown.ts).
import { appendFileSync } from 'node:fs';

import { previewHeaders, REPORTS } from './security-headers.mjs';

/** @returns {import('vite').Plugin} */
export function securityPreview() {
  return {
    name: 'northstar-security-preview',
    config: () => ({
      preview: {
        headers: previewHeaders(process.env.NS_STORAGE_ORIGIN || undefined),
        // the scanner reaches this machine as host.docker.internal (`make dast`); never set otherwise. Docker forwards
        // that name to 127.0.0.1, and `localhost` is ::1 on macOS
        ...(process.env.NS_PREVIEW_HOSTS
          ? { host: '127.0.0.1', allowedHosts: process.env.NS_PREVIEW_HOSTS.split(',') }
          : {}),
      },
    }),
    configurePreviewServer(server) {
      server.middlewares.use(REPORTS, (req, res) => {
        let body = '';
        req.on('data', (chunk) => (body += chunk));
        req.on('end', () => {
          const file = process.env.NS_CSP_REPORT_FILE;
          if (file) appendFileSync(file, `${body.replace(/\s+/g, ' ')}\n`);
          res.statusCode = 204;
          res.end();
        });
      });
    },
  };
}
