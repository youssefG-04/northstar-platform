import { useI18n } from '@northstar/i18n';
import { AxisBottom, AxisLeft, AxisRight } from '@visx/axis';
import { Group } from '@visx/group';
import { scaleLinear, scaleTime } from '@visx/scale';
import { LinePath } from '@visx/shape';
import { useState, type KeyboardEvent } from 'react';

import { ChartFrame, Tooltip } from './ChartFrame';
import { anchorFor, margins } from './layout';
import {
  horizontalDirection,
  horizontalRange,
  needsDirectionCue,
  nextKey,
  valueAxisSide,
  type TimeDirection,
} from './direction';

export interface LineSeries {
  id: string;
  label: string;
  points: { t: string; v: number }[]; // ISO dates, same dates in every series
}

const AXIS_TEXT = { fill: 'var(--ns-color-chart-axis)', fontSize: 12, fontFamily: 'inherit' };
const color = (i: number) => `var(--ns-chart-series-${(i % 8) + 1})`;

/**
 * Time-series line chart (DESIGN_SYSTEM §8): 2px lines, markers >= 8px on the active date, legend for >= 2 series and
 * direct end labels for <= 4. Time direction per chart (ADR-0025): 'reading' runs right -> left in Arabic;
 * 'left-to-right' keeps the LTR convention and shows a cue. Keyboard moves a crosshair through the dates.
 */
export function LineChart({
  title,
  series,
  format,
  formatDate,
  timeDirection = 'reading',
  height = 280,
}: {
  title: string;
  series: LineSeries[];
  format: (value: number) => string;
  formatDate: (iso: string) => string;
  timeDirection?: TimeDirection;
  height?: number;
}) {
  const { dir, t, number } = useI18n();
  // Axis ticks use compact numbers above 6 digits (DESIGN_SYSTEM §8); tooltips and the table show full values.
  const compact = (v: number) => number(v, { notation: 'compact', maximumFractionDigits: 1 });
  const direction = horizontalDirection('time', dir, timeDirection);
  const dates = series[0]?.points.map((p) => p.t) ?? [];
  const [active, setActive] = useState<number | null>(null);
  const [focused, setFocused] = useState(0);
  const values = series.flatMap((s) => s.points.map((p) => p.v));
  const cue = needsDirectionCue('time', dir, direction) ? t('chart.timeLeftToRight') : undefined;

  return (
    <ChartFrame
      title={title}
      cue={cue}
      legend={series.map((s, i) => ({ id: s.id, label: s.label, color: color(i) }))}
      table={{
        columns: [
          { key: 'date', header: t('chart.date') },
          ...series.map((s) => ({ key: s.id, header: s.label, numeric: true })),
        ],
        rows: dates.map((d, i) => ({
          date: formatDate(d),
          ...Object.fromEntries(series.map((s) => [s.id, <bdi key={s.id}>{format(s.points[i]?.v ?? 0)}</bdi>])),
        })),
      }}
    >
      {(width) => {
        const side = valueAxisSide(direction);
        const endSide = side === 'left' ? 'right' : 'left';
        const probe = scaleLinear({ domain: [Math.min(0, ...values), Math.max(1, ...values)], nice: true });
        const m = margins(
          side,
          probe.ticks(4).map(compact),
          series.length <= 4 ? series.map((s) => s.label) : [],
          endSide,
        );
        const innerW = Math.max(0, width - m.left - m.right);
        const innerH = height - m.top - m.bottom;
        const x = scaleTime({
          domain: [new Date(dates[0] ?? 0), new Date(dates.at(-1) ?? 0)],
          range: horizontalRange(innerW, direction),
        });
        const y = scaleLinear({
          domain: [Math.min(0, ...values), Math.max(1, ...values)],
          range: [innerH, 0],
          nice: true,
        });
        const onKey = (event: KeyboardEvent<SVGGElement>) => {
          const forward = nextKey(direction);
          const backward = forward === 'ArrowLeft' ? 'ArrowRight' : 'ArrowLeft';
          const target =
            event.key === 'Home'
              ? 0
              : event.key === 'End'
                ? dates.length - 1
                : event.key === forward
                  ? focused + 1
                  : event.key === backward
                    ? focused - 1
                    : focused;
          if (target === focused || target < 0 || target >= dates.length) return;
          event.preventDefault();
          setFocused(target);
          setActive(target);
          (event.currentTarget.querySelector(`[data-index="${target}"]`) as SVGGElement | null)?.focus();
        };
        const describe = (i: number) =>
          `${formatDate(dates[i] ?? '')}: ${series.map((s) => `${s.label} ${format(s.points[i]?.v ?? 0)}`).join('، ')}`;
        const at = (i: number) => x(new Date(dates[i] ?? 0));
        return (
          <>
            <svg width={width} height={height} role="group" aria-label={title}>
              <Group left={m.left} top={m.top}>
                {y.ticks(4).map((tick) => (
                  <line
                    key={tick}
                    x1={0}
                    x2={innerW}
                    y1={y(tick)}
                    y2={y(tick)}
                    stroke="var(--ns-color-chart-grid)"
                    strokeWidth={1}
                  />
                ))}
                {series.map((s, i) => (
                  <LinePath
                    key={s.id}
                    data={s.points}
                    x={(p) => x(new Date(p.t))}
                    y={(p) => y(p.v)}
                    stroke={color(i)}
                    strokeWidth={2}
                    strokeLinejoin="round"
                    strokeLinecap="round"
                  />
                ))}
                {series.length <= 4
                  ? series.map((s) => {
                      const last = s.points.at(-1);
                      if (!last) return null;
                      const toEnd = direction === 'rtl' ? -8 : 8;
                      return (
                        <text
                          key={s.id}
                          x={x(new Date(last.t)) + toEnd}
                          y={y(last.v)}
                          dy="0.35em"
                          textAnchor={anchorFor(direction === 'rtl' ? 'left' : 'right', dir)}
                          fontSize={12}
                          fill="var(--ns-color-text-secondary)"
                        >
                          {s.label}
                        </text>
                      );
                    })
                  : null}
                <g role="list" onKeyDown={onKey}>
                  {dates.map((d, i) => (
                    <g
                      key={d}
                      role="listitem"
                      data-index={i}
                      tabIndex={i === focused ? 0 : -1}
                      aria-label={describe(i)}
                      onFocus={() => setActive(i)}
                      onBlur={() => setActive(null)}
                      onMouseEnter={() => setActive(i)}
                      onMouseLeave={() => setActive(null)}
                      className="outline-none"
                    >
                      <rect
                        x={at(i) - innerW / Math.max(1, dates.length) / 2}
                        y={0}
                        width={innerW / Math.max(1, dates.length)}
                        height={innerH}
                        fill="transparent"
                      />
                      {active === i ? (
                        <>
                          <line
                            x1={at(i)}
                            x2={at(i)}
                            y1={0}
                            y2={innerH}
                            stroke="var(--ns-color-focus-ring)"
                            strokeWidth={1}
                          />
                          {series.map((s, k) => (
                            <circle
                              key={s.id}
                              cx={at(i)}
                              cy={y(s.points[i]?.v ?? 0)}
                              r={4.5}
                              fill={color(k)}
                              stroke="var(--ns-color-bg-surface)"
                              strokeWidth={2}
                            />
                          ))}
                        </>
                      ) : null}
                    </g>
                  ))}
                </g>
                <AxisBottom
                  top={innerH}
                  scale={x}
                  numTicks={Math.min(6, dates.length)}
                  hideTicks
                  stroke="var(--ns-color-chart-grid)"
                  tickFormat={(v) => formatDate((v as Date).toISOString())}
                  tickLabelProps={() => ({ ...AXIS_TEXT, textAnchor: 'middle' })}
                />
                {side === 'left' ? (
                  <AxisLeft
                    scale={y}
                    numTicks={4}
                    hideAxisLine
                    hideTicks
                    tickFormat={(v) => compact(Number(v))}
                    tickLabelProps={() => ({ ...AXIS_TEXT, textAnchor: anchorFor('left', dir), dx: -4 })}
                  />
                ) : (
                  <AxisRight
                    left={innerW}
                    scale={y}
                    numTicks={4}
                    hideAxisLine
                    hideTicks
                    tickFormat={(v) => compact(Number(v))}
                    tickLabelProps={() => ({ ...AXIS_TEXT, textAnchor: anchorFor('right', dir), dx: 4 })}
                  />
                )}
              </Group>
            </svg>
            {active !== null ? (
              <Tooltip x={m.left + at(active)} y={m.top + Math.min(...series.map((s) => y(s.points[active]?.v ?? 0)))}>
                <div className="font-medium">{formatDate(dates[active] ?? '')}</div>
                {series.map((s, k) => (
                  <div key={s.id} className="flex items-center gap-2">
                    <span
                      aria-hidden="true"
                      className="inline-block size-2 rounded-full"
                      style={{ background: color(k) }}
                    />
                    {s.label} <bdi className="ns-tabular ms-auto">{format(s.points[active]?.v ?? 0)}</bdi>
                  </div>
                ))}
              </Tooltip>
            ) : null}
          </>
        );
      }}
    </ChartFrame>
  );
}
