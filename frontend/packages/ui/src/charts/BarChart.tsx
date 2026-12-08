import { useI18n } from '@northstar/i18n';
import { AxisBottom, AxisLeft, AxisRight } from '@visx/axis';
import { Group } from '@visx/group';
import { PatternLines } from '@visx/pattern';
import { scaleBand, scaleLinear } from '@visx/scale';
import { BarRounded } from '@visx/shape';
import { useId, useState, type KeyboardEvent, type ReactNode } from 'react';

import { ChartFrame, Tooltip, type TableColumn } from './ChartFrame';
import { anchorFor, LINE_HEIGHT, margins, wrapLabel } from './layout';
import { horizontalDirection, horizontalRange, nextKey, valueAxisSide } from './direction';

export interface BarDatum {
  key: string;
  label: string;
  value: number;
  /** the label in the table view, e.g. a link to the record; `label` otherwise */
  labelCell?: ReactNode;
  /** the table view's extra columns for this bar, by column key */
  cells?: Record<string, ReactNode>;
}

const AXIS_TEXT = { fill: 'var(--ns-color-chart-axis)', fontSize: 12, fontFamily: 'inherit' };

/**
 * Single-series bar chart over categories (DESIGN_SYSTEM §8): 4px rounded data-ends anchored to the baseline, gaps
 * between bars, one value axis, recessive grid. Values below zero grow down from a marked zero line (margins). Categories mirror in RTL (reading order carries meaning); values never
 * invert. Keyboard: Tab into the chart, arrows move through bars in data order (mirrored with the axis).
 */
export function BarChart({
  title,
  data,
  valueLabel,
  format,
  height = 280,
  texture = false,
  axisFormat,
  columns = [],
  categoryLabel,
}: {
  title: string;
  data: BarDatum[];
  valueLabel: string;
  format: (value: number) => string;
  height?: number;
  texture?: boolean;
  /** value-axis ticks; compact numbers by default */
  axisFormat?: (value: number) => string;
  /** extra columns in the table view, after the value (each bar gives its cells) */
  columns?: TableColumn[];
  /** the table view's header for the categories; "Category" by default */
  categoryLabel?: string;
}) {
  const { dir, t, number } = useI18n();
  // Axis ticks use compact numbers above 6 digits (DESIGN_SYSTEM §8); tooltips and the table show full values.
  const compact = axisFormat ?? ((v: number) => number(v, { notation: 'compact', maximumFractionDigits: 1 }));
  const direction = horizontalDirection('category', dir);
  const patternId = useId().replace(/:/g, '');
  const [active, setActive] = useState<number | null>(null);
  const [focused, setFocused] = useState(0);
  const max = Math.max(0, ...data.map((d) => d.value));
  const min = Math.min(0, ...data.map((d) => d.value));
  const domain = [min, max || (min ? 0 : 1)];

  return (
    <ChartFrame
      title={title}
      table={{
        columns: [
          { key: 'label', header: categoryLabel ?? t('chart.category') },
          { key: 'value', header: valueLabel, numeric: true },
          ...columns,
        ],
        rows: data.map((d) => ({
          ...d.cells,
          label: d.labelCell ?? d.label,
          value: <bdi>{format(d.value)}</bdi>,
        })),
      }}
    >
      {(width) => {
        const side = valueAxisSide(direction);
        const probe = scaleLinear({ domain, nice: true });
        const m = margins(side, probe.ticks(4).map(compact), [], side === 'left' ? 'right' : 'left');
        const innerW = Math.max(0, width - m.left - m.right);
        // Category labels wrap to the width of their band, so neighbours never overlap on a narrow screen.
        const band = data.length ? innerW / data.length : innerW;
        const lines = new Map(data.map((d) => [d.key, wrapLabel(d.label, Math.max(band - 6, 0))]));
        const tallest = Math.max(1, ...[...lines.values()].map((l) => l.length));
        m.bottom += (tallest - 1) * LINE_HEIGHT;
        const innerH = height - m.top - m.bottom;
        const x = scaleBand({
          domain: data.map((d) => d.key),
          range: horizontalRange(innerW, direction),
          padding: 0.35,
        });
        const y = scaleLinear({ domain, range: [innerH, 0], nice: true });
        const zero = y(0);
        const onKey = (event: KeyboardEvent<SVGGElement>) => {
          const step =
            event.key === nextKey(direction)
              ? 1
              : event.key === (nextKey(direction) === 'ArrowLeft' ? 'ArrowRight' : 'ArrowLeft')
                ? -1
                : 0;
          const target = event.key === 'Home' ? 0 : event.key === 'End' ? data.length - 1 : focused + step;
          if (target === focused || target < 0 || target >= data.length) return;
          event.preventDefault();
          setFocused(target);
          setActive(target);
          (event.currentTarget.querySelector(`[data-index="${target}"]`) as SVGGElement | null)?.focus();
        };
        const shown = active === null ? null : data[active];
        return (
          <>
            <svg width={width} height={height} role="group" aria-label={title}>
              {texture ? (
                <PatternLines
                  id={patternId}
                  height={6}
                  width={6}
                  stroke="var(--ns-chart-series-1)"
                  strokeWidth={1.5}
                  orientation={['diagonal']}
                />
              ) : null}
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
                {min < 0 ? (
                  <line x1={0} x2={innerW} y1={zero} y2={zero} stroke="var(--ns-color-chart-axis)" strokeWidth={1} />
                ) : null}
                <g role="list" onKeyDown={onKey}>
                  {data.map((d, i) => {
                    const barX = x(d.key) ?? 0;
                    const up = d.value >= 0;
                    const barY = up ? y(d.value) : zero;
                    const barH = Math.abs(y(d.value) - zero);
                    return (
                      <g
                        key={d.key}
                        role="listitem"
                        data-index={i}
                        tabIndex={i === focused ? 0 : -1}
                        aria-label={`${d.label}: ${format(d.value)}`}
                        onFocus={() => setActive(i)}
                        onBlur={() => setActive(null)}
                        onMouseEnter={() => setActive(i)}
                        onMouseLeave={() => setActive(null)}
                        className="outline-none"
                      >
                        <rect x={barX - 4} y={0} width={x.bandwidth() + 8} height={innerH} fill="transparent" />
                        <BarRounded
                          x={barX}
                          y={barY}
                          width={x.bandwidth()}
                          height={barH}
                          radius={4}
                          top={up}
                          bottom={!up}
                          fill={texture ? `url(#${patternId})` : 'var(--ns-chart-series-1)'}
                          stroke={texture ? 'var(--ns-chart-series-1)' : 'none'}
                        />
                        {active === i ? (
                          <rect
                            x={barX - 3}
                            y={barY - 3}
                            width={x.bandwidth() + 6}
                            height={barH + 6}
                            rx={6}
                            fill="none"
                            stroke="var(--ns-color-focus-ring)"
                            strokeWidth={2}
                          />
                        ) : null}
                      </g>
                    );
                  })}
                </g>
                <AxisBottom
                  top={innerH}
                  scale={x}
                  tickFormat={(key) => key}
                  hideTicks
                  stroke="var(--ns-color-chart-grid)"
                  tickLabelProps={() => ({ ...AXIS_TEXT, textAnchor: 'middle' })}
                  tickComponent={({ formattedValue, x: tx, y: ty, ...props }) => (
                    <text x={tx} y={ty} {...props}>
                      {(lines.get(formattedValue ?? '') ?? ['']).map((line, i) => (
                        <tspan key={i} x={tx} dy={i === 0 ? '0.71em' : LINE_HEIGHT}>
                          {line}
                        </tspan>
                      ))}
                    </text>
                  )}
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
            {shown ? (
              <Tooltip x={m.left + (x(shown.key) ?? 0) + x.bandwidth() / 2} y={m.top + y(shown.value)}>
                <div className="font-medium">{shown.label}</div>
                <bdi className="ns-tabular">{format(shown.value)}</bdi>
              </Tooltip>
            ) : null}
          </>
        );
      }}
    </ChartFrame>
  );
}
