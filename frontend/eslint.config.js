// Flat config shared by every workspace package. Security-relevant patterns are also enforced by Semgrep (tools/semgrep).
import js from '@eslint/js';
import globals from 'globals';
import reactHooks from 'eslint-plugin-react-hooks';
import tseslint from 'typescript-eslint';

import northstar from './tools/eslint-plugin-northstar.js';

export default tseslint.config(
  { ignores: ['**/dist/**', '**/coverage/**', '**/playwright-report/**', '**/test-results/**', '**/schema.d.ts'] },
  js.configs.recommended,
  ...tseslint.configs.strict,
  {
    files: ['**/*.{ts,tsx}'],
    languageOptions: { globals: { ...globals.browser } },
    plugins: { 'react-hooks': reactHooks, northstar },
    rules: {
      ...reactHooks.configs.recommended.rules,
      'northstar/logical-classes': 'error',
      'northstar/no-raw-colors': 'error',
      'no-restricted-syntax': [
        'error',
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: 'Use <SanitizedHtml> (FRONTEND_ARCHITECTURE §12).',
        },
      ],
      'no-restricted-imports': [
        'error',
        {
          paths: [
            {
              name: 'lucide-react',
              message: 'Use <Icon name=...> from @northstar/ui (mirroring registry, DESIGN_SYSTEM §7).',
            },
          ],
        },
      ],
      'no-restricted-globals': [
        'error',
        { name: 'fetch', message: 'All server I/O goes through @northstar/api-client (FRONTEND_ARCHITECTURE §2).' },
      ],
    },
  },
  { files: ['packages/ui/src/components/icons.tsx'], rules: { 'no-restricted-imports': 'off' } },
  { files: ['packages/api-client/src/**', '**/*.test.{ts,tsx}', 'e2e/**'], rules: { 'no-restricted-globals': 'off' } },
  { files: ['e2e/**'], languageOptions: { globals: { ...globals.node } } },
);
