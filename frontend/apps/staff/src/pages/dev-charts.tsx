/** Development-only chart playground (S0.6 chart spike, ADR-0025). Not routed in production builds. */
import { useI18n } from '@northstar/i18n';
import { BarChart, LineChart } from '@northstar/ui';

import { LanguageToggle } from '../shell/layouts';

const clients = [
  { key: 'nile', label: 'Nile Foods', value: 1_200_000 },
  { key: 'delta', label: 'Delta Bank', value: 860_000 },
  { key: 'cairo', label: 'Cairo Bites', value: 2_150_000 },
  { key: 'giza', label: 'Giza Telecom', value: 640_000 },
  { key: 'alex', label: 'Alex Mall', value: 1_480_000 },
];
const months = ['2026-06-01', '2026-07-01', '2026-08-01', '2026-09-01', '2026-10-01', '2026-11-01'];
const series = [
  { id: 'revenue', label: 'Revenue', values: [820, 910, 1040, 980, 1150, 1230] },
  { id: 'cost', label: 'Delivery cost', values: [540, 600, 650, 700, 690, 720] },
].map((s) => ({ id: s.id, label: s.label, points: months.map((t, i) => ({ t, v: (s.values[i] ?? 0) * 1000 })) }));

export function DevChartsPage() {
  const { money, date, locale } = useI18n();
  const format = (v: number) => money(v * 100, 'EGP');
  const formatDate = (iso: string) => date(iso, { month: 'short', year: '2-digit' });
  return (
    <main id="main" className="mx-auto flex max-w-5xl flex-col gap-6 bg-page p-6 text-ink">
      <div className="flex items-center justify-between">
        <h1 className="text-heading-lg font-semibold">Charts ({locale})</h1>
        <LanguageToggle />
      </div>
      <BarChart title="Revenue by client" data={clients} valueLabel="Revenue" format={format} />
      <LineChart
        title="Revenue and cost (time follows reading direction)"
        series={series}
        format={format}
        formatDate={formatDate}
      />
      <LineChart
        title="Same data, time left to right"
        series={series}
        format={format}
        formatDate={formatDate}
        timeDirection="left-to-right"
      />
      <BarChart
        title="Texture fill (print, forced colours)"
        data={clients.slice(0, 3)}
        valueLabel="Revenue"
        format={format}
        texture
      />
    </main>
  );
}
