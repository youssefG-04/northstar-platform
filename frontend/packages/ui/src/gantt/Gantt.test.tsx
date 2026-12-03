import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { axeViolations, renderIn } from '../test-utils';
import { Gantt, type GanttItem } from './Gantt';

const items: GanttItem[] = [
  { id: 'plan', kind: 'phase', title: 'Plan', start: '2026-11-16', end: '2026-11-24' },
  { id: 'brief', kind: 'task', title: 'Brief', start: '2026-11-16', end: '2026-11-18', editable: true },
  { id: 'design', kind: 'task', title: 'Design', start: '2026-11-18', end: '2026-11-24', dependsOn: ['brief'] },
  { id: 'live', kind: 'milestone', title: 'Go live', end: '2026-12-05', editable: true },
];

describe.each(['en', 'ar'] as const)('gantt in %s', (locale) => {
  it('is accessible, has one tab stop, flags dependency clashes in words and moves with the arrow keys', async () => {
    const { container } = renderIn(
      locale,
      <Gantt
        label="Timeline"
        items={items}
        today="2026-11-20"
        zoom="week"
        onZoomChange={() => undefined}
        onReschedule={() => Promise.resolve()}
      />,
    );
    expect(await axeViolations(container)).toEqual([]);
    const grid = screen.getByRole('grid', { name: 'Timeline' });
    expect(grid.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
    expect(screen.getByText(locale === 'ar' ? /تبدأ قبل انتهاء Brief/ : /Starts before Brief ends/)).toBeTruthy();

    const cells = screen.getAllByRole('gridcell');
    act(() => cells[0]?.focus());
    fireEvent.keyDown(grid, { key: 'ArrowDown' });
    fireEvent.keyDown(grid, { key: locale === 'ar' ? 'ArrowLeft' : 'ArrowRight' }); // to the dates, mirrored
    expect(document.activeElement).toBe(cells[3]);
    expect(cells[3]?.getAttribute('tabindex')).toBe('0');
  });

  it('changes dates through the dialog, the alternative to dragging', async () => {
    const onReschedule = vi.fn(() => Promise.resolve());
    renderIn(
      locale,
      <Gantt
        label="Timeline"
        items={items}
        today="2026-11-20"
        zoom="month"
        onZoomChange={() => undefined}
        onReschedule={onReschedule}
      />,
    );
    const grid = screen.getByRole('grid');
    act(() => screen.getAllByRole('gridcell')[2]?.focus()); // Brief, its name
    fireEvent.keyDown(grid, { key: locale === 'ar' ? 'ArrowLeft' : 'ArrowRight' });
    fireEvent.keyDown(grid, { key: 'Enter' });
    const dialog = await screen.findByRole('dialog');
    const [start, end] = dialog.querySelectorAll('input');
    fireEvent.change(start as HTMLInputElement, { target: { value: '2026-11-17' } });
    fireEvent.change(end as HTMLInputElement, { target: { value: '2026-11-16' } });
    expect(dialog.querySelector('button[type="submit"]')?.hasAttribute('disabled')).toBe(true); // ends before start
    fireEvent.change(end as HTMLInputElement, { target: { value: '2026-11-19' } });
    fireEvent.submit(dialog.querySelector('form') as HTMLFormElement);
    await waitFor(() => expect(onReschedule).toHaveBeenCalledWith(items[1], '2026-11-17', '2026-11-19'));
  });
});
