import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { axeViolations, renderIn } from '../test-utils';
import { AllowanceMeter, KpiTile } from './Kpi';

const states = { warning: 'Nearly used', danger: 'Used up' };

describe.each(['en', 'ar'] as const)('KPI components in %s', (locale) => {
  it('a tile shows its value, or says why the figure is missing instead of showing zero (L-15, N-17)', async () => {
    const { container } = renderIn(
      locale,
      <div>
        <KpiTile
          label="Revenue"
          state={{ kind: 'value', value: 'EGP 1.2M', full: 'EGP 1,200,000.00' }}
          delta={{ text: '↑ 12% vs last month', tone: 'good' }}
        />
        <KpiTile label="Cost" state={{ kind: 'unavailable', reason: 'Some people have no cost rate' }} />
        <KpiTile label="Margin" state={{ kind: 'restricted', reason: 'You cannot see cost' }} />
      </div>,
    );
    expect(await axeViolations(container)).toEqual([]);
    expect(screen.getByText('EGP 1.2M').getAttribute('title')).toBe('EGP 1,200,000.00');
    expect(screen.getByText('↑ 12% vs last month')).toBeTruthy();
    const cost = screen.getByRole('region', { name: 'Cost' });
    expect(cost.textContent).toContain('Some people have no cost rate');
    expect(cost.textContent).not.toMatch(/\d/);
  });

  it('a meter names its thresholds in words at 80% and 100%, and the overage', async () => {
    const { container } = renderIn(
      locale,
      <div>
        <AllowanceMeter label="Retainer A" used={20} total={40} summary="20 of 40 h" states={states} />
        <AllowanceMeter label="Retainer B" used={34} total={40} summary="34 of 40 h" states={states} />
        <AllowanceMeter label="Retainer C" used={46} total={40} summary="46 of 40 h" states={states} over="+6 h" />
      </div>,
    );
    expect(await axeViolations(container)).toEqual([]);
    const meters = screen.getAllByRole('meter');
    expect(meters.map((m) => m.getAttribute('aria-valuenow'))).toEqual(['50', '85', '100']);
    expect(meters[1]?.getAttribute('aria-valuetext')).toBe('34 of 40 h');
    expect(screen.getAllByText('Nearly used')).toHaveLength(1);
    expect(screen.getAllByText('Used up')).toHaveLength(1);
    expect(screen.getByText('· +6 h')).toBeTruthy();
  });
});
