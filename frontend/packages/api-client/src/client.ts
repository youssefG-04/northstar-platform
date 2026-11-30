import createClient, { type Middleware } from 'openapi-fetch';
import createQueryHooks from 'openapi-react-query';

import { applyPolicy, problemFrom } from './http';
import type { paths } from './schema';

const policy: Middleware = {
  onRequest({ request }) {
    return applyPolicy(request);
  },
  async onResponse({ response }) {
    if (!response.ok && response.status !== 304) throw await problemFrom(response);
    return response;
  },
};

/** The typed client for /api/v1 (generated types; never hand-edited). Errors are thrown as ProblemError. */
export const api = createClient<paths>({
  baseUrl: globalThis.location?.origin ?? '',
  credentials: 'same-origin',
  // Resolved per call (not captured at import), so tests and instrumentation can wrap fetch.
  fetch: (request: Request) => globalThis.fetch(request),
});
api.use(policy);

/** TanStack Query hooks over the same client, e.g. $api.useQuery('get', '/api/v1/me'). */
export const $api = createQueryHooks(api);

export type { paths };
export type Schemas = import('./schema').components['schemas'];
