import { ProblemError } from '@northstar/api-client';
import { describe, expect, it, vi } from 'vitest';

import { withStepUp } from './index';

describe('withStepUp', () => {
  it('retries once after re-authentication when the server asks for step-up', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ status: 200 }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    let calls = 0;
    const action = vi.fn(async () => {
      calls += 1;
      if (calls === 1) throw new ProblemError(403, { code: 'auth.step_up_required' });
      return 'ok';
    });
    await expect(withStepUp(action, async () => 'secret')).resolves.toBe('ok');
    expect(action).toHaveBeenCalledTimes(2);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });

  it('does not retry other errors, or when the user cancels', async () => {
    const forbidden = new ProblemError(403, { code: 'policy.forbidden' });
    await expect(
      withStepUp(
        () => Promise.reject(forbidden),
        async () => 'x',
      ),
    ).rejects.toBe(forbidden);
    const stepUp = new ProblemError(403, { code: 'auth.step_up_required' });
    await expect(
      withStepUp(
        () => Promise.reject(stepUp),
        async () => null,
      ),
    ).rejects.toBe(stepUp);
  });
});
