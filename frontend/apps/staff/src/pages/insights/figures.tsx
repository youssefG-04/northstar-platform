/** Figures as text (S1.10): a value, "unavailable" with its reasons, or "restricted"; never an invented zero (N-17).
 * Shared by Insights and the role homes. */
import { type Schemas } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { type KpiState } from '@northstar/ui';
import { useMemo, type ReactNode } from 'react';

type FigureOut = Schemas['FigureOut'];
export type MaybeFigure = FigureOut | null | undefined;

/** Text for figures: the value, or why it is unavailable. Tiles have room for the reason; a grid row gives it once,
 * under the row's name, and its cells only say "unavailable", so the numbers stay in narrow columns. */
export function useFigures() {
  const { t, money, number } = useI18n();
  return useMemo(() => {
    const reasons = (figures: MaybeFigure[]) =>
      [...new Set(figures.flatMap((f) => (f && f.value == null ? f.reasons : [])))]
        .map((r) => t(`insights.reason.${r}` as MessageKey))
        .join(' · ');
    const unavailable = (f: FigureOut): KpiState => ({
      kind: 'unavailable',
      reason: [t('insights.unavailable'), reasons([f])].filter(Boolean).join(': '),
    });
    const restricted: KpiState = { kind: 'restricted', reason: t('insights.restricted') };
    const percent = (value: number) => number(value / 10000, { style: 'percent', maximumFractionDigits: 1 });
    return {
      /** For a tile: whole pounds, compact from a million up; the exact amount on hover. */
      money: (f: MaybeFigure): KpiState => {
        if (f == null) return restricted;
        if (f.value == null) return unavailable(f);
        const pounds = f.value / 100;
        const short = number(pounds, {
          style: 'currency',
          currency: 'EGP',
          maximumFractionDigits: Math.abs(pounds) >= 1_000_000 ? 1 : 0,
          notation: Math.abs(pounds) >= 1_000_000 ? 'compact' : 'standard',
        });
        return { kind: 'value', value: short, full: money(f.value, 'EGP') };
      },
      count: (f: MaybeFigure): KpiState =>
        f == null ? restricted : f.value == null ? unavailable(f) : { kind: 'value', value: number(f.value) },
      percent: (f: MaybeFigure): KpiState =>
        f == null ? restricted : f.value == null ? unavailable(f) : { kind: 'value', value: percent(f.value) },
      /** For a grid cell. */
      cell: (f: FigureOut, format: 'money' | 'percent') =>
        f.value == null ? (
          <span className="text-sm text-ink-secondary">{t('insights.unavailable')}</span>
        ) : (
          <span className="ns-tabular">{format === 'money' ? money(f.value, 'EGP') : percent(f.value)}</span>
        ),
      /** Under a row's name: why its unavailable figures are unavailable. */
      why: (figures: MaybeFigure[]) => {
        const text = reasons(figures);
        return text ? `${t('insights.unavailable')}: ${text}` : '';
      },
      hours: (minutes: number) => number(minutes / 60, { maximumFractionDigits: 1 }),
      /** Why figures are unavailable, without the "Unavailable" label. */
      reasons,
    };
  }, [t, money, number]);
}

/** A row's name, and why any of its figures is unavailable. */
export function RowName({ children, why }: { children: ReactNode; why: string }) {
  return (
    <div className="flex min-w-48 max-w-72 flex-col gap-0.5 whitespace-normal">
      {children}
      {why ? <span className="text-sm text-ink-secondary">{why}</span> : null}
    </div>
  );
}
