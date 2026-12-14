import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';

import { renderIn } from '../test-utils';
import { Button } from './Button';
import { Dialog } from './Dialog';

/** A page that renders its dialog only while it is open, as the portal's decision dialog does. */
function Page() {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <Button onClick={() => setAsking(true)}>Request changes</Button>
      {asking ? (
        <Dialog open onOpenChange={(open) => !open && setAsking(false)} title="Request changes">
          <Button onClick={() => setAsking(false)}>Cancel</Button>
        </Dialog>
      ) : null}
    </>
  );
}

describe('dialogs give the focus back (WCAG 2.4.3)', () => {
  it('to what opened them, when the page removes them as they close', async () => {
    renderIn('en', <Page />);
    const opener = screen.getByRole('button', { name: 'Request changes' });
    opener.focus();
    fireEvent.click(opener);
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toBeTruthy();
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    });
    await waitFor(() => expect(document.activeElement).toBe(opener));
  });
});
