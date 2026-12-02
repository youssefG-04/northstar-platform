/** Shared pieces of the commercial screens (S1.4): line editor, totals, statuses and error mapping. */
import { $api, type Schemas } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Icon, SelectField, StatusBadge, TextField, type Tone } from '@northstar/ui';

import { toMajor, toMinor } from '../pipeline/shared';

export type Proposal = Schemas['ProposalOut'];
export type Agreement = Schemas['AgreementOut'];
export type ChangeOrder = Schemas['ChangeOrderOut'];
export type Service = Schemas['ServiceOut'];
export type TaxCode = Schemas['TaxCodeOut'];
type Formatters = ReturnType<typeof useI18n>;

export const UNITS = ['hour', 'day', 'deliverable', 'month', 'item'] as const;
export type Unit = (typeof UNITS)[number];

const TONES: Record<string, Tone> = {
  draft: 'neutral',
  submitted: 'warning',
  returned: 'warning',
  approved: 'info',
  sent: 'info',
  accepted: 'success',
  declined: 'danger',
  superseded: 'neutral',
  active: 'success',
  ended: 'neutral',
  terminated: 'neutral',
  client_approved: 'success',
  applied: 'success',
  rejected: 'danger',
};

export function DocumentStatus({ status }: { status: string }) {
  const { t } = useI18n();
  return <StatusBadge tone={TONES[status] ?? 'neutral'} label={t(`commercial.status.${status}` as MessageKey)} />;
}

export const lockHeader = (lock: number) => ({ 'If-Match': `"${lock}"` });

/** "12.500" -> "12.5" for display, in the reader's digits. */
export function quantity(value: string | number, f: Formatters): string {
  return f.number(Number(value), { maximumFractionDigits: 3 });
}

export function percent(bp: number, f: Formatters): string {
  return f.number(bp / 10_000, { style: 'percent', maximumFractionDigits: 2 });
}

/** A line as edited: text inputs, converted to the API shape on save. */
export interface DraftLine {
  key: string;
  service_id: string;
  description_en: string;
  description_ar: string;
  unit: Unit;
  quantity: string;
  price: string; // major units; empty = the rate-card price
  discount: string; // percent
  tax_code_id: string;
  allowance?: boolean;
}

let counter = 0;
export const newKey = () => `line-${++counter}`;

export function emptyLine(): DraftLine {
  return {
    key: newKey(),
    service_id: '',
    description_en: '',
    description_ar: '',
    unit: 'hour',
    quantity: '1',
    price: '',
    discount: '',
    tax_code_id: '',
  };
}

interface StoredLine {
  service_id?: string | null;
  description_en: string;
  description_ar: string;
  unit: string;
  quantity: string | number;
  unit_price_minor: number;
  list_price_minor?: number | null;
  custom_price?: boolean;
  discount_bp: number;
  tax_code_id?: string | null;
  allowance?: boolean;
}

export function toDraft(line: StoredLine, currency: string): DraftLine {
  const usesList = line.list_price_minor != null && !line.custom_price;
  return {
    key: newKey(),
    service_id: line.service_id ?? '',
    description_en: line.description_en,
    description_ar: line.description_ar,
    unit: (UNITS as readonly string[]).includes(line.unit) ? (line.unit as Unit) : 'item',
    quantity: String(Number(line.quantity)),
    price: usesList ? '' : toMajor(line.unit_price_minor, currency),
    discount: line.discount_bp ? String(line.discount_bp / 100) : '',
    tax_code_id: line.tax_code_id ?? '',
    ...(line.allowance !== undefined ? { allowance: line.allowance } : {}),
  };
}

/** The API shape; null when a number cannot be read (the field shows the error). */
export function toPayload(line: DraftLine, currency: string) {
  const price = line.price.trim() ? toMinor(line.price, currency) : undefined;
  const discount = line.discount.trim() ? Math.round(Number(line.discount.replace('٫', '.')) * 100) : 0;
  return {
    ...(line.service_id ? { service_id: line.service_id } : { unit: line.unit }),
    ...(line.description_en ? { description_en: line.description_en } : {}),
    ...(line.description_ar ? { description_ar: line.description_ar } : {}),
    quantity: line.quantity.replace('٫', '.') || '0',
    ...(price !== undefined && price !== null ? { unit_price_minor: price } : {}),
    discount_bp: Number.isFinite(discount) ? discount : 0,
    ...(line.tax_code_id ? { tax_code_id: line.tax_code_id } : {}),
    ...(line.allowance !== undefined ? { allowance: line.allowance } : {}),
  };
}

export function useCatalogue(legalEntityId?: string) {
  const services = $api.useQuery('get', '/api/v1/commercial/services', { params: { query: {} } });
  const taxes = $api.useQuery('get', '/api/v1/finance/tax-codes', {
    params: { query: legalEntityId ? { legal_entity_id: legalEntityId } : {} },
  });
  return {
    services: (services.data ?? []).filter((s) => !s.archived),
    taxCodes: (taxes.data ?? []).filter((c) => !c.archived),
  };
}

export const serviceName = (s: { name_en: string; name_ar: string }, locale: string) =>
  (locale === 'ar' ? s.name_ar || s.name_en : s.name_en || s.name_ar) || '';

/** Editable lines. Totals per line come from the server (`totals`), never from the browser alone. */
export function LinesEditor({
  lines,
  onChange,
  currency,
  services,
  taxCodes,
  totals,
  errors,
  disabled,
  allowance,
  idPrefix,
}: {
  lines: DraftLine[];
  onChange: (lines: DraftLine[]) => void;
  currency: string;
  services: Service[];
  taxCodes: TaxCode[];
  totals?: (number | undefined)[] | undefined;
  errors: Record<string, string>;
  disabled?: boolean;
  allowance?: boolean;
  idPrefix: string;
}) {
  const f = useI18n();
  const { t, locale, money } = f;
  const set = (index: number, patch: Partial<DraftLine>) =>
    onChange(lines.map((line, i) => (i === index ? { ...line, ...patch } : line)));
  const fieldError = (index: number, name: string) =>
    errors[`lines.${index}.${name}`] ?? errors[`lines[${index}].${name}`] ?? errors[`lines[${index}]`];
  return (
    <div className="flex flex-col gap-3">
      {lines.length === 0 ? <p className="text-ink-muted">{t('commercial.lines.empty')}</p> : null}
      <ol className="flex flex-col gap-3">
        {lines.map((line, index) => {
          const id = `${idPrefix}-${index}`;
          const service = services.find((s) => s.id === line.service_id);
          const label = t('commercial.lines.line', { n: index + 1 });
          return (
            <li key={line.key} aria-label={label} className="rounded-md border border-line p-3">
              <fieldset disabled={disabled} className="grid gap-3 sm:grid-cols-6">
                <legend className="sr-only">{label}</legend>
                <SelectField
                  id={`${id}-service`}
                  label={t('commercial.lines.service')}
                  className="sm:col-span-3"
                  value={line.service_id}
                  error={fieldError(index, 'service_id')}
                  options={[
                    { value: '', label: t('commercial.lines.custom') },
                    ...services.map((s) => ({ value: s.id, label: serviceName(s, locale) })),
                  ]}
                  onChange={(e) => {
                    const chosen = services.find((s) => s.id === e.target.value);
                    set(index, { service_id: e.target.value, ...(chosen ? { unit: chosen.unit as Unit } : {}) });
                  }}
                />
                <TextField
                  id={`${id}-description`}
                  label={locale === 'ar' ? t('commercial.lines.descriptionAr') : t('commercial.lines.description')}
                  className="sm:col-span-3"
                  value={locale === 'ar' ? line.description_ar : line.description_en}
                  placeholder={service ? serviceName(service, locale) : ''}
                  error={fieldError(index, 'description_en')}
                  onChange={(e) =>
                    set(
                      index,
                      locale === 'ar' ? { description_ar: e.target.value } : { description_en: e.target.value },
                    )
                  }
                />
                <TextField
                  id={`${id}-quantity`}
                  label={t('commercial.lines.quantity')}
                  inputMode="decimal"
                  value={line.quantity}
                  error={fieldError(index, 'quantity')}
                  onChange={(e) => set(index, { quantity: e.target.value })}
                />
                <SelectField
                  id={`${id}-unit`}
                  label={t('commercial.lines.unit')}
                  value={line.unit}
                  disabled={Boolean(service)}
                  error={fieldError(index, 'unit')}
                  options={UNITS.map((u) => ({ value: u, label: t(`commercial.unit.${u}` as MessageKey) }))}
                  onChange={(e) => set(index, { unit: e.target.value as Unit })}
                />
                <TextField
                  id={`${id}-price`}
                  label={t('commercial.lines.price', { currency })}
                  inputMode="decimal"
                  value={line.price}
                  placeholder={service ? t('commercial.lines.listPrice') : ''}
                  error={fieldError(index, 'unit_price_minor')}
                  onChange={(e) => set(index, { price: e.target.value })}
                />
                <TextField
                  id={`${id}-discount`}
                  label={t('commercial.lines.discount')}
                  inputMode="decimal"
                  value={line.discount}
                  error={fieldError(index, 'discount_bp')}
                  onChange={(e) => set(index, { discount: e.target.value })}
                />
                <SelectField
                  id={`${id}-tax`}
                  label={t('commercial.lines.tax')}
                  value={line.tax_code_id}
                  error={fieldError(index, 'tax_code_id')}
                  options={[
                    { value: '', label: t('commercial.lines.noTax') },
                    ...taxCodes.map((c) => ({
                      value: c.id,
                      label: `${c.code} (${c.current_rate_bp === null ? '—' : percent(c.current_rate_bp, f)})`,
                    })),
                  ]}
                  onChange={(e) => set(index, { tax_code_id: e.target.value })}
                />
                <div className="flex items-end justify-between gap-2 sm:col-span-1">
                  <p className="flex flex-col">
                    <span className="text-sm text-ink-muted">{t('commercial.lines.total')}</span>
                    <span className="ns-tabular font-medium">
                      {totals?.[index] !== undefined ? money(totals[index] ?? 0, currency) : '—'}
                    </span>
                  </p>
                  {disabled ? null : (
                    <Button
                      variant="ghost"
                      compact
                      aria-label={t('commercial.lines.remove', { n: index + 1 })}
                      onClick={() => onChange(lines.filter((_, i) => i !== index))}
                    >
                      <Icon name="close" />
                    </Button>
                  )}
                </div>
                {allowance ? (
                  <label htmlFor={`${id}-allowance`} className="flex items-center gap-2 text-sm sm:col-span-6">
                    <input
                      id={`${id}-allowance`}
                      type="checkbox"
                      checked={line.allowance ?? true}
                      onChange={(e) => set(index, { allowance: e.target.checked })}
                    />
                    {t('commercial.lines.allowance')}
                  </label>
                ) : null}
              </fieldset>
            </li>
          );
        })}
      </ol>
      {disabled ? null : (
        <Button className="self-start" onClick={() => onChange([...lines, emptyLine()])}>
          <Icon name="plus" />
          {t('commercial.lines.add')}
        </Button>
      )}
    </div>
  );
}

export interface Totals {
  gross_minor: number;
  discount_minor: number;
  tax_minor: number;
  total_minor: number;
  taxes?: Record<string, number>;
}

export function TotalsPanel({ totals, currency }: { totals: Totals; currency: string }) {
  const f = useI18n();
  const { t, money } = f;
  const row = (label: string, value: number, strong = false) => (
    <div className={`flex justify-between gap-6 ${strong ? 'border-t border-line pt-2 font-semibold' : ''}`}>
      <dt>{label}</dt>
      <dd className="ns-tabular">{money(value, currency)}</dd>
    </div>
  );
  return (
    <dl aria-label={t('commercial.totals')} className="ms-auto flex w-full max-w-sm flex-col gap-1">
      {row(t('commercial.subtotal'), totals.gross_minor)}
      {totals.discount_minor ? row(t('commercial.discountTotal'), -totals.discount_minor) : null}
      {Object.entries(totals.taxes ?? {}).map(([bp, amount]) => (
        <div key={bp} className="flex justify-between gap-6">
          <dt>{t('commercial.taxAt', { rate: percent(Number(bp), f) })}</dt>
          <dd className="ns-tabular">{money(amount, currency)}</dd>
        </div>
      ))}
      {!totals.taxes && totals.tax_minor ? row(t('commercial.taxTotal'), totals.tax_minor) : null}
      {row(t('commercial.total'), totals.total_minor, true)}
    </dl>
  );
}

/** Field errors keyed like the server reports them (`lines[0].quantity`) plus a readable summary. */
export function fieldErrors(error: unknown, t: Formatters['t']): Record<string, string> {
  const body = (error as { body?: { errors?: { field?: string; code?: string }[] } } | null)?.body;
  const out: Record<string, string> = {};
  for (const e of body?.errors ?? []) {
    if (e.field) out[e.field] ??= t(`crm.error.${e.code ?? 'invalid'}` as MessageKey);
  }
  return out;
}
