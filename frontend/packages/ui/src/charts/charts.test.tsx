import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { axeViolations, renderIn } from '../test-utils';
import { BarChart } from './BarChart';
import { horizontalDirection, needsDirectionCue, nextKey } from './direction';
import { LineChart } from './LineChart';

const bars = [
  { key: 'nile', label: 'Nile Foods', value: 120 },
  { key: 'delta', label: 'Delta Bank', value: 80 },
  { key: 'cairo', label: 'Cairo Bites', value: 200 },
];
const series = [
  {
    id: 'revenue',
    label: 'Revenue',
    points: [
      { t: '2026-01-01', v: 10 },
      { t: '2026-02-01', v: 30 },
      { t: '2026-03-01', v: 20 },
    ],
  },
  {
    id: 'cost',
    label: 'Cost',
    points: [
      { t: '2026-01-01', v: 5 },
      { t: '2026-02-01', v: 12 },
      { t: '2026-03-01', v: 9 },
    ],
  },
];
const fmt = (v: number) => `EGP ${v}`;
const barX = (container: HTMLElement, i: number) => {
  const path = container.querySelector(`[data-index="${i}"] path`);
  return Number(path?.getAttribute('d')?.match(/^M([\d.]+)/)?.[1]);
};

describe('adaptive RTL rules (ADR-0025)', () => {
  it('mirrors categories and reading-direction time, never scatter; left-to-right time gets a cue', () => {
    expect(horizontalDirection('category', 'rtl')).toBe('rtl');
    expect(horizontalDirection('time', 'rtl')).toBe('rtl');
    expect(horizontalDirection('time', 'rtl', 'left-to-right')).toBe('ltr');
    expect(horizontalDirection('scatter', 'rtl')).toBe('ltr');
    expect(needsDirectionCue('time', 'rtl', 'ltr')).toBe(true);
    expect(nextKey('rtl')).toBe('ArrowLeft');
  });
});

describe.each(['en', 'ar'] as const)('charts in %s', (locale) => {
  it('bar chart: accessible, categories in reading order, values never inverted', async () => {
    const { container } = renderIn(
      locale,
      <BarChart title="Revenue by client" data={bars} valueLabel="Revenue" format={fmt} />,
    );
    expect(await axeViolations(container)).toEqual([]);
    const [first, last] = [barX(container, 0), barX(container, 2)];
    expect(locale === 'ar' ? first > last : first < last).toBe(true);
    const heights = [0, 1, 2].map((i) => container.querySelector(`[data-index="${i}"] path`)?.getAttribute('d') ?? '');
    const top = (d: string) => Number(d.match(/^M[\d.]+,([\d.]+)/)?.[1]);
    expect(top(heights[2] ?? '')).toBeLessThan(top(heights[0] ?? '')); // 200 is taller than 120 in both directions
  });

  it('bar chart: values below zero grow down from a marked zero line', async () => {
    const margins = [
      { key: 'up', label: 'Nile Foods', value: 30 },
      { key: 'down', label: 'Delta Bank', value: -20 },
    ];
    const { container } = renderIn(
      locale,
      <BarChart title="Margin by client" data={margins} valueLabel="Margin" format={(v) => `${v}%`} />,
    );
    expect(await axeViolations(container)).toEqual([]);
    const top = (i: number) =>
      Number(
        container
          .querySelector(`[data-index="${i}"] path`)
          ?.getAttribute('d')
          ?.match(/^M[\d.]+,([\d.]+)/)?.[1],
      );
    const zero = [...container.querySelectorAll('line')].find(
      (l) => l.getAttribute('stroke') === 'var(--ns-color-chart-axis)',
    );
    expect(zero).toBeTruthy();
    const zeroY = Number(zero?.getAttribute('y1'));
    expect(top(0)).toBeLessThan(zeroY); // above the line
    expect(top(1)).toBeGreaterThanOrEqual(zeroY); // starts at the line and grows down
    expect(screen.getByRole('listitem', { name: 'Delta Bank: -20%' })).toBeTruthy();
  });

  it('bar chart: the table view can name its categories, link them and add columns', () => {
    const data = bars.map((b) => ({
      ...b,
      labelCell: <a href={`/clients/${b.key}`}>{b.label}</a>,
      cells: { change: '↑' },
    }));
    renderIn(
      locale,
      <BarChart
        title="Margin by client"
        data={data}
        valueLabel="Margin"
        format={fmt}
        categoryLabel="Client"
        columns={[{ key: 'change', header: 'Change' }]}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: /table|جدول/ }));
    const table = screen.getByRole('table', { name: 'Margin by client' });
    expect([...table.querySelectorAll('th[scope="col"]')].map((th) => th.textContent)).toEqual([
      'Client',
      'Margin',
      'Change',
    ]);
    expect(table.querySelectorAll('tbody a')).toHaveLength(3);
  });

  it('bar chart: keyboard moves through bars in data order, with mirrored arrows in RTL', () => {
    renderIn(locale, <BarChart title="Revenue by client" data={bars} valueLabel="Revenue" format={fmt} />);
    const first = screen.getByRole('listitem', { name: 'Nile Foods: EGP 120' });
    first.focus();
    fireEvent.keyDown(first, { key: locale === 'ar' ? 'ArrowLeft' : 'ArrowRight' });
    expect(document.activeElement).toBe(screen.getByRole('listitem', { name: 'Delta Bank: EGP 80' }));
    fireEvent.keyDown(document.activeElement as Element, { key: 'End' });
    expect(document.activeElement).toBe(screen.getByRole('listitem', { name: 'Cairo Bites: EGP 200' }));
  });

  it('every chart has a table view with the same data', () => {
    renderIn(locale, <BarChart title="Revenue by client" data={bars} valueLabel="Revenue" format={fmt} />);
    fireEvent.click(screen.getByRole('button', { name: /table|جدول/ }));
    const table = screen.getByRole('table', { name: 'Revenue by client' });
    expect(table.querySelectorAll('tbody tr')).toHaveLength(3);
    expect(table.textContent).toContain('EGP 200');
  });

  it('line chart: legend for 2 series, crosshair keyboard, time direction per setting', async () => {
    const { container } = renderIn(
      locale,
      <LineChart title="Margin" series={series} format={fmt} formatDate={(d) => d.slice(0, 7)} />,
    );
    expect(await axeViolations(container)).toEqual([]);
    expect(screen.getByRole('list', { name: /Legend|مفتاح/ })).toBeTruthy();
    const point = screen.getByRole('listitem', { name: /2026-01: Revenue EGP 10/ });
    point.focus();
    fireEvent.keyDown(point, { key: locale === 'ar' ? 'ArrowLeft' : 'ArrowRight' });
    expect(document.activeElement?.getAttribute('aria-label')).toMatch(/^2026-02/);
    expect(screen.queryByText(/left to right|اليسار إلى اليمين/)).toBeNull(); // reading direction: no cue
  });

  it('line chart: a left-to-right time axis in an Arabic UI says so', () => {
    renderIn(
      locale,
      <LineChart
        title="Margin"
        series={series}
        format={fmt}
        formatDate={(d) => d.slice(0, 7)}
        timeDirection="left-to-right"
      />,
    );
    expect(screen.queryByText(/left to right|اليسار إلى اليمين/) !== null).toBe(locale === 'ar');
  });
});

describe('text anchors follow visual intent in both page directions', () => {
  it('maps extend-left / extend-right to the anchor that means it in LTR and RTL pages', async () => {
    const { anchorFor } = await import('./layout');
    expect([anchorFor('left', 'ltr'), anchorFor('right', 'ltr')]).toEqual(['end', 'start']);
    expect([anchorFor('left', 'rtl'), anchorFor('right', 'rtl')]).toEqual(['start', 'end']);
  });
});

describe('category labels on a narrow chart', () => {
  it('wrap to the width of their band, whole words, never splitting a word', async () => {
    const { wrapLabel } = await import('./layout');
    expect(wrapLabel('1–30 days late', 60)).toEqual(['1–30', 'days', 'late']);
    expect(wrapLabel('1–30 days late', 80)).toEqual(['1–30 days', 'late']);
    expect(wrapLabel('Over 90 days', 400)).toEqual(['Over 90 days']);
    expect(wrapLabel('Extraordinarily', 20)).toEqual(['Extraordinarily']);
    expect(wrapLabel('', 20)).toEqual(['']);
  });
});
