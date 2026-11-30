import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { axeViolations, renderIn } from '../test-utils';
import { DataGrid, type GridColumn } from './DataGrid';
import { TextField } from './Field';
import { FormErrorSummary } from './FormErrorSummary';
import { EmptyState, ErrorState, NoPermissionState, PlanLimitState } from './States';
import { StatusBadge } from './StatusBadge';

interface Row {
  id: string;
  name: string;
  amount: number;
}
const columns: GridColumn<Row>[] = [
  { id: 'name', header: 'Name', cell: (r) => r.name },
  { id: 'amount', header: 'Amount', cell: (r) => r.amount, align: 'end' },
];
const rows: Row[] = [
  { id: '1', name: 'Nile Creative', amount: 10 },
  { id: '2', name: 'Delta Media', amount: 20 },
];

describe.each(['en', 'ar'] as const)('components in %s', (locale) => {
  it('the five standard states are accessible', async () => {
    const { container } = renderIn(
      locale,
      <div>
        <EmptyState title="Nothing yet" body="Start here" />
        <EmptyState variant="no-results" onClearFilters={() => undefined} />
        <ErrorState message="Failed" requestId="req-123" onRetry={() => undefined} />
        <NoPermissionState whoCanGrant="An Owner" />
        <PlanLimitState />
      </div>,
    );
    expect(await axeViolations(container)).toEqual([]);
    expect(screen.getByText('req-123').tagName).toBe('BDI');
  });

  it('the grid is accessible, aligns numbers at the end and moves focus with arrow keys (mirrored in RTL)', async () => {
    const { container } = renderIn(
      locale,
      <DataGrid label="Accounts" columns={columns} rows={rows} getRowId={(r) => r.id} status="ready" empty={null} />,
    );
    expect(await axeViolations(container)).toEqual([]);
    const grid = screen.getByRole('grid', { name: 'Accounts' });
    const firstCell = container.querySelector<HTMLElement>('[data-cell="1:0"]');
    expect(container.querySelector('[data-cell="1:1"]')).toHaveClass('text-end');
    firstCell?.focus();
    fireEvent.keyDown(grid, { key: 'ArrowDown' });
    fireEvent.keyDown(grid, { key: locale === 'ar' ? 'ArrowLeft' : 'ArrowRight' });
    expect(document.activeElement).toBe(container.querySelector('[data-cell="1:1"]'));
  });

  it('grid renders its error and empty states instead of rows', () => {
    const retry = vi.fn();
    renderIn(
      locale,
      <DataGrid
        label="Accounts"
        columns={columns}
        rows={undefined}
        getRowId={(r) => r.id}
        status="error"
        error={{ requestId: 'r-9' }}
        onRetry={retry}
        empty={null}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: /try again|حاول/i }));
    expect(retry).toHaveBeenCalled();
  });

  it('fields link hint and error; the summary announces problems', async () => {
    const { container } = renderIn(
      locale,
      <form>
        <FormErrorSummary items={[{ fieldId: 'email', message: 'Enter an email' }]} />
        <TextField id="email" label="Email" hint="Work address" error="Enter an email" />
      </form>,
    );
    const input = screen.getByLabelText(/Email/);
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input.getAttribute('aria-describedby')).toBe('email-hint email-error');
    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it('status badges carry an icon and a text label, never colour alone', () => {
    renderIn(locale, <StatusBadge tone="danger" label="Rejected" />);
    const badge = screen.getByText('Rejected');
    expect(badge.querySelector('svg')).not.toBeNull();
  });
});
