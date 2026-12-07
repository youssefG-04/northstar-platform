import { ProblemError } from '@northstar/api-client';
import { TestI18nProvider as I18nProvider } from '@northstar/i18n/testing';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StepUpProvider, useStepUp } from './step-up';

function Privileged({ action }: { action: () => Promise<string> }) {
  const run = useStepUp();
  const [result, setResult] = useState('');
  return (
    <button
      type="button"
      onClick={() => void run(action).then(setResult, (e: Error) => setResult(`failed: ${e.message}`))}
    >
      grant {result}
    </button>
  );
}

afterEach(() => vi.unstubAllGlobals());

describe('step-up prompt', () => {
  it('asks for the password, re-authenticates, and retries the action once', async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ status: 200 }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    let attempts = 0;
    const action = async () => {
      attempts += 1;
      if (attempts === 1) throw new ProblemError(403, { code: 'auth.step_up_required', title: 'Confirm' });
      return 'done';
    };
    render(
      <I18nProvider locale="en">
        <StepUpProvider>
          <Privileged action={action} />
        </StepUpProvider>
      </I18nProvider>,
    );
    fireEvent.click(screen.getByRole('button', { name: /grant/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Confirm it is you' });
    fireEvent.change(screen.getByLabelText(/Password/), { target: { value: 'Nile-sunrise-2027!' } });
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
    await waitFor(() => expect(screen.getByRole('button', { name: /grant done/ })).toBeTruthy());
    expect(dialog).not.toBeInTheDocument();
    expect(attempts).toBe(2);
    const [request] = fetchMock.mock.calls[0] as unknown as [Request];
    expect(request.url).toContain('/_allauth/browser/v1/auth/reauthenticate');
  });
});
