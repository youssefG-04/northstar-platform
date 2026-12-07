/** Commercial settings (S1.4): services with effort templates, job roles, rate cards, cost rates (COST), the
 * discount-approval threshold (L-7), and the finance foundation (legal entities, tax codes with dated rates). */
import { $api, api, ProblemError, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Dialog, Icon, SelectField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { EInvoicingDialog } from '../billing/registration';
import { serviceName, UNITS, fieldErrors, percent } from '../commercial/shared';
import { toMajor, toMinor } from '../pipeline/shared';
import { today } from '../time/task';

type Service = Schemas['ServiceOut'];
type RateCard = Schemas['RateCardOut'];
type Entity = Schemas['EntityOut'];
type TaxCode = Schemas['TaxCodeOut'];

function Section({
  id,
  title,
  action,
  children,
}: {
  id: string;
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={id} className="text-heading-sm font-semibold">
          {title}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function Failure({ message }: { message: string | null }) {
  return message ? (
    <p role="alert" className="text-danger">
      {message}
    </p>
  ) : null;
}

function useSaver() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = async (action: () => Promise<unknown>, onDone?: () => void) => {
    setFailure(null);
    try {
      await action();
      setErrors({});
      await queryClient.invalidateQueries();
      onDone?.();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return { save, failure, errors };
}

// services and job roles ------------------------------------------------------------------------------------------

function ServiceDialog({ service, onClose }: { service: Service | null; onClose: () => void }) {
  const { t, locale } = useI18n();
  const roles = $api.useQuery('get', '/api/v1/commercial/job-roles');
  const [form, setForm] = useState({
    name_en: service?.name_en ?? '',
    name_ar: service?.name_ar ?? '',
    category: service?.category ?? '',
    unit: (service?.unit ?? 'hour') as (typeof UNITS)[number],
    effort: (service?.effort ?? []).map((e) => ({
      job_role_id: e.job_role_id,
      hours: String(e.minutes_per_unit / 60),
    })),
  });
  const { save, failure, errors } = useSaver();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const body = {
      name_en: form.name_en,
      name_ar: form.name_ar,
      category: form.category,
      unit: form.unit,
      effort: form.effort
        .filter((e) => e.job_role_id)
        .map((e) => ({ job_role_id: e.job_role_id, minutes_per_unit: Math.round(Number(e.hours) * 60) })),
    };
    void save(
      () =>
        service
          ? api.PUT('/api/v1/commercial/services/{service_id}', { params: { path: { service_id: service.id } }, body })
          : api.POST('/api/v1/commercial/services', { body }),
      onClose,
    );
  };
  const roleName = (r: { name_en: string; name_ar: string }) => serviceName(r, locale);
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={service ? t('catalogue.editService') : t('catalogue.newService')}
    >
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <TextField
          id="service-name-en"
          label={t('catalogue.nameEn')}
          value={form.name_en}
          error={errors.name_en}
          onChange={(e) => setForm({ ...form, name_en: e.target.value })}
        />
        <TextField
          id="service-name-ar"
          label={t('catalogue.nameAr')}
          dir="rtl"
          value={form.name_ar}
          onChange={(e) => setForm({ ...form, name_ar: e.target.value })}
        />
        <TextField
          id="service-category"
          label={t('catalogue.category')}
          value={form.category}
          onChange={(e) => setForm({ ...form, category: e.target.value })}
        />
        <SelectField
          id="service-unit"
          label={t('commercial.lines.unit')}
          value={form.unit}
          options={UNITS.map((u) => ({ value: u, label: t(`commercial.unit.${u}` as MessageKey) }))}
          onChange={(e) => setForm({ ...form, unit: e.target.value as (typeof UNITS)[number] })}
        />
        <fieldset className="flex flex-col gap-3">
          <legend className="font-medium">{t('catalogue.effort')}</legend>
          <p className="text-sm text-ink-muted">{t('catalogue.effortHelp')}</p>
          {form.effort.map((e, index) => (
            <div key={index} className="grid grid-cols-[1fr_8rem_auto] gap-2">
              <SelectField
                id={`effort-${index}-role`}
                label={t('catalogue.jobRole')}
                value={e.job_role_id}
                options={[
                  { value: '', label: '—' },
                  ...(roles.data ?? []).map((r) => ({ value: r.id, label: roleName(r) })),
                ]}
                onChange={(ev) =>
                  setForm({
                    ...form,
                    effort: form.effort.map((x, i) => (i === index ? { ...x, job_role_id: ev.target.value } : x)),
                  })
                }
              />
              <TextField
                id={`effort-${index}-hours`}
                label={t('catalogue.hoursPerUnit')}
                inputMode="decimal"
                value={e.hours}
                onChange={(ev) =>
                  setForm({
                    ...form,
                    effort: form.effort.map((x, i) => (i === index ? { ...x, hours: ev.target.value } : x)),
                  })
                }
              />
              <Button
                variant="ghost"
                compact
                className="self-end"
                aria-label={t('commercial.lines.remove', { n: index + 1 })}
                onClick={() => setForm({ ...form, effort: form.effort.filter((_, i) => i !== index) })}
              >
                <Icon name="close" />
              </Button>
            </div>
          ))}
          <Button
            className="self-start"
            onClick={() => setForm({ ...form, effort: [...form.effort, { job_role_id: '', hours: '1' }] })}
          >
            <Icon name="plus" />
            {t('catalogue.addEffort')}
          </Button>
        </fieldset>
        <Failure message={failure} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit">
            {t('common.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function ServicesSection({ manage }: { manage: boolean }) {
  const { t, locale } = useI18n();
  const services = $api.useQuery('get', '/api/v1/commercial/services', { params: { query: {} } });
  const roles = $api.useQuery('get', '/api/v1/commercial/job-roles');
  const [editing, setEditing] = useState<Service | null | 'new'>(null);
  const [role, setRole] = useState('');
  const { save, failure } = useSaver();
  return (
    <Section
      id="catalogue-services"
      title={t('catalogue.services')}
      action={
        manage ? (
          <Button onClick={() => setEditing('new')}>
            <Icon name="plus" />
            {t('catalogue.newService')}
          </Button>
        ) : null
      }
    >
      {(services.data ?? []).length === 0 ? (
        <p className="text-ink-muted">{t('catalogue.noServices')}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {(services.data ?? []).map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>
                <bdi className="font-medium">{serviceName(s, locale)}</bdi>
                <span className="ms-2 text-sm text-ink-muted">
                  {t(`commercial.unit.${s.unit}` as MessageKey)}
                  {s.category ? ` · ${s.category}` : ''}
                </span>
              </span>
              {manage ? (
                <Button compact onClick={() => setEditing(s)}>
                  <Icon name="edit" />
                  {t('client.edit')}
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      <h3 className="mt-2 font-semibold">{t('catalogue.jobRoles')}</h3>
      <p className="text-ink-secondary">
        {(roles.data ?? []).map((r) => serviceName(r, locale)).join(locale === 'ar' ? '، ' : ', ') || '—'}
      </p>
      {manage ? (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (role.trim())
              void save(
                () => api.POST('/api/v1/commercial/job-roles', { body: { name_en: role } }),
                () => setRole(''),
              );
          }}
        >
          <TextField
            id="new-role"
            label={t('catalogue.newJobRole')}
            value={role}
            onChange={(e) => setRole(e.target.value)}
          />
          <Button type="submit">
            <Icon name="plus" />
            {t('catalogue.addJobRole')}
          </Button>
        </form>
      ) : null}
      <Failure message={failure} />
      {editing ? <ServiceDialog service={editing === 'new' ? null : editing} onClose={() => setEditing(null)} /> : null}
    </Section>
  );
}

// rate cards ----------------------------------------------------------------------------------------------------

function RateCardDialog({ card, onClose }: { card: RateCard | null; onClose: () => void }) {
  const { t, locale } = useI18n();
  const services = $api.useQuery('get', '/api/v1/commercial/services', { params: { query: {} } });
  const currency0 = card?.currency ?? 'EGP';
  const [form, setForm] = useState({
    name: card?.name ?? '',
    currency: currency0,
    valid_from: card?.valid_from ?? new Date().toISOString().slice(0, 10),
    valid_to: card?.valid_to ?? '',
    prices: Object.fromEntries(
      (card?.lines ?? [])
        .filter((l) => l.service_id)
        .map((l) => [l.service_id ?? '', toMajor(l.price_minor, currency0)]),
    ) as Record<string, string>,
  });
  const { save, failure, errors } = useSaver();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const body = {
      name: form.name,
      currency: form.currency.toUpperCase(),
      valid_from: form.valid_from,
      valid_to: form.valid_to || null,
      lines: Object.entries(form.prices)
        .filter(([, v]) => v.trim())
        .map(([service_id, v]) => ({ service_id, price_minor: toMinor(v, form.currency.toUpperCase()) ?? -1 })),
    };
    void save(
      () =>
        card
          ? api.PUT('/api/v1/commercial/rate-cards/{card_id}', { params: { path: { card_id: card.id } }, body })
          : api.POST('/api/v1/commercial/rate-cards', { body }),
      onClose,
    );
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={card ? t('catalogue.editRateCard') : t('catalogue.newRateCard')}
    >
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <TextField
          id="card-name"
          label={t('catalogue.cardName')}
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-3">
          <TextField
            id="card-currency"
            label={t('opportunity.field.currency')}
            value={form.currency}
            error={errors.currency}
            maxLength={3}
            onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })}
          />
          <TextField
            id="card-from"
            type="date"
            label={t('catalogue.validFrom')}
            value={form.valid_from}
            error={errors.valid_from}
            onChange={(e) => setForm({ ...form, valid_from: e.target.value })}
          />
          <TextField
            id="card-to"
            type="date"
            label={t('catalogue.validTo')}
            value={form.valid_to}
            error={errors.valid_to}
            onChange={(e) => setForm({ ...form, valid_to: e.target.value })}
          />
        </div>
        <fieldset className="flex flex-col gap-2">
          <legend className="font-medium">{t('catalogue.prices')}</legend>
          {(services.data ?? [])
            .filter((s) => !s.archived)
            .map((s) => (
              <TextField
                key={s.id}
                id={`price-${s.id}`}
                inputMode="decimal"
                label={`${serviceName(s, locale)} (${t(`commercial.unit.${s.unit}` as MessageKey)})`}
                value={form.prices[s.id] ?? ''}
                onChange={(e) => setForm({ ...form, prices: { ...form.prices, [s.id]: e.target.value } })}
              />
            ))}
        </fieldset>
        {errors.lines ? (
          <p role="alert" className="text-danger">
            {errors.lines}
          </p>
        ) : null}
        <Failure message={failure} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit">
            {t('common.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function RateCardsSection({ manage }: { manage: boolean }) {
  const { t, date } = useI18n();
  const cards = $api.useQuery('get', '/api/v1/commercial/rate-cards');
  const [editing, setEditing] = useState<RateCard | null | 'new'>(null);
  return (
    <Section
      id="catalogue-cards"
      title={t('catalogue.rateCards')}
      action={
        manage ? (
          <Button onClick={() => setEditing('new')}>
            <Icon name="plus" />
            {t('catalogue.newRateCard')}
          </Button>
        ) : null
      }
    >
      <p className="text-sm text-ink-muted">{t('catalogue.rateCardsHelp')}</p>
      {(cards.data ?? []).length === 0 ? (
        <p className="text-ink-muted">{t('catalogue.noRateCards')}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {(cards.data ?? []).map((c) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>
                <bdi className="font-medium">{c.name}</bdi>
                <span className="ms-2 text-sm text-ink-muted">
                  {c.currency} · {date(c.valid_from)}
                  {c.valid_to ? ` – ${date(c.valid_to)}` : ''} · {t('catalogue.priceCount', { count: c.lines.length })}
                </span>
              </span>
              {manage ? (
                <Button compact onClick={() => setEditing(c)}>
                  <Icon name="edit" />
                  {t('client.edit')}
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {editing ? <RateCardDialog card={editing === 'new' ? null : editing} onClose={() => setEditing(null)} /> : null}
    </Section>
  );
}

function CostRatesSection() {
  const { t, locale, money, date } = useI18n();
  const rates = $api.useQuery('get', '/api/v1/commercial/cost-rates', { retry: false });
  const roles = $api.useQuery('get', '/api/v1/commercial/job-roles');
  const [form, setForm] = useState({
    job_role_id: '',
    currency: 'EGP',
    cost: '',
    valid_from: new Date().toISOString().slice(0, 10),
  });
  const { save, failure, errors } = useSaver();
  if ((rates.error as unknown) instanceof ProblemError) return null; // COST only
  const roleName = (id: string) =>
    serviceName((roles.data ?? []).find((r) => r.id === id) ?? { name_en: '', name_ar: '' }, locale);
  return (
    <Section id="catalogue-costs" title={t('catalogue.costRates')}>
      <p className="text-sm text-ink-muted">{t('catalogue.costRatesHelp')}</p>
      <ul className="flex flex-col divide-y divide-line">
        {(rates.data ?? []).map((r) => (
          <li key={r.id} className="flex justify-between gap-2 py-2">
            <bdi>{roleName(r.job_role_id)}</bdi>
            <span className="ns-tabular">
              {money(r.cost_minor, r.currency)} · {date(r.valid_from)}
            </span>
          </li>
        ))}
      </ul>
      <form
        className="grid gap-2 sm:grid-cols-5 sm:items-end"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void save(
            () =>
              api.POST('/api/v1/commercial/cost-rates', {
                body: {
                  job_role_id: form.job_role_id,
                  currency: form.currency,
                  valid_from: form.valid_from,
                  cost_minor: toMinor(form.cost, form.currency) ?? -1,
                },
              }),
            () => setForm({ ...form, cost: '' }),
          );
        }}
      >
        <SelectField
          id="cost-role"
          label={t('catalogue.jobRole')}
          value={form.job_role_id}
          error={errors.job_role_id}
          options={[
            { value: '', label: '—' },
            ...(roles.data ?? []).map((r) => ({ value: r.id, label: serviceName(r, locale) })),
          ]}
          onChange={(e) => setForm({ ...form, job_role_id: e.target.value })}
        />
        <TextField
          id="cost-currency"
          label={t('opportunity.field.currency')}
          value={form.currency}
          maxLength={3}
          onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })}
        />
        <TextField
          id="cost-amount"
          label={t('catalogue.costPerHour')}
          inputMode="decimal"
          value={form.cost}
          error={errors.cost_minor}
          onChange={(e) => setForm({ ...form, cost: e.target.value })}
        />
        <TextField
          id="cost-from"
          type="date"
          label={t('catalogue.validFrom')}
          value={form.valid_from}
          onChange={(e) => setForm({ ...form, valid_from: e.target.value })}
        />
        <Button type="submit">
          <Icon name="plus" />
          {t('catalogue.addCostRate')}
        </Button>
      </form>
      <Failure message={failure} />
    </Section>
  );
}

function ThresholdSection({ manage }: { manage: boolean }) {
  const f = useI18n();
  const { t } = f;
  const settings = $api.useQuery('get', '/api/v1/commercial/settings', { retry: false });
  const [value, setValue] = useState<string | null>(null);
  const { save, failure } = useSaver();
  if (!settings.data) return null;
  const current = value ?? String(settings.data.discount_threshold_bp / 100);
  return (
    <Section id="catalogue-threshold" title={t('catalogue.threshold')}>
      <p className="text-ink-secondary">
        {t('catalogue.thresholdHelp', { value: percent(settings.data.discount_threshold_bp, f) })}
      </p>
      {manage ? (
        <form
          className="flex flex-wrap items-end gap-2"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            void save(
              () =>
                api.PUT('/api/v1/commercial/settings', {
                  body: { discount_threshold_bp: Math.round(Number(current) * 100) },
                }),
              () => setValue(null),
            );
          }}
        >
          <TextField
            id="threshold"
            label={t('catalogue.thresholdPercent')}
            inputMode="decimal"
            value={current}
            onChange={(e) => setValue(e.target.value)}
          />
          <Button type="submit">{t('common.save')}</Button>
        </form>
      ) : null}
      <Failure message={failure} />
    </Section>
  );
}

export function CommercialSettingsPage() {
  const { t } = useI18n();
  const { can } = useAuth();
  return (
    <>
      <h1 className="mb-6 text-heading-lg font-semibold">{t('catalogue.title')}</h1>
      <div className="flex flex-col gap-6">
        <ServicesSection manage={can('catalogue:manage')} />
        <RateCardsSection manage={can('catalogue:manage')} />
        <CostRatesSection />
        <ThresholdSection manage={can('org.settings:manage')} />
      </div>
    </>
  );
}

// finance foundation --------------------------------------------------------------------------------------------

function EntityDialog({ entity, onClose }: { entity: Entity | null; onClose: () => void }) {
  const { t } = useI18n();
  const [form, setForm] = useState({
    name_en: entity?.name_en ?? '',
    name_ar: entity?.name_ar ?? '',
    country: entity?.country ?? 'EG',
    base_currency: entity?.base_currency ?? 'EGP',
    tax_registration: entity?.tax_registration ?? '',
    address: entity?.address ?? '',
    prefix: entity?.prefix ?? '',
    is_default: entity?.is_default ?? false,
  });
  const { save, failure, errors } = useSaver();
  const field = (id: keyof typeof form, label: MessageKey, extra: { dir?: 'rtl'; maxLength?: number } = {}) => (
    <TextField
      id={`entity-${id}`}
      label={t(label)}
      value={String(form[id])}
      error={errors[id]}
      {...extra}
      onChange={(e) => setForm({ ...form, [id]: e.target.value })}
    />
  );
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={entity ? t('finance.editEntity') : t('finance.newEntity')}
    >
      <form
        className="flex flex-col gap-4"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void save(
            () =>
              entity
                ? api.PATCH('/api/v1/finance/legal-entities/{entity_id}', {
                    params: { path: { entity_id: entity.id } },
                    body: form,
                  })
                : api.POST('/api/v1/finance/legal-entities', { body: form }),
            onClose,
          );
        }}
      >
        {field('name_en', 'catalogue.nameEn')}
        {field('name_ar', 'catalogue.nameAr', { dir: 'rtl' })}
        <div className="grid gap-3 sm:grid-cols-3">
          {field('country', 'finance.country', { maxLength: 2 })}
          {field('base_currency', 'finance.baseCurrency', { maxLength: 3 })}
          {field('prefix', 'finance.prefix', { maxLength: 10 })}
        </div>
        {field('tax_registration', 'finance.taxRegistration')}
        {field('address', 'finance.address')}
        <label htmlFor="entity-default" className="flex items-center gap-2">
          <input
            id="entity-default"
            type="checkbox"
            checked={form.is_default}
            onChange={(e) => setForm({ ...form, is_default: e.target.checked })}
          />
          {t('finance.default')}
        </label>
        <Failure message={failure} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit">
            {t('common.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function TaxCodeDialog({ code, entities, onClose }: { code: TaxCode | null; entities: Entity[]; onClose: () => void }) {
  const { t } = useI18n();
  const [form, setForm] = useState({
    legal_entity_id: code?.legal_entity_id ?? entities.find((e) => e.is_default)?.id ?? '',
    code: code?.code ?? '',
    name_en: code?.name_en ?? '',
    name_ar: code?.name_ar ?? '',
    rates: (code?.rates ?? [{ rate_bp: 1400, valid_from: new Date().toISOString().slice(0, 10) }]).map((r) => ({
      rate: String(r.rate_bp / 100),
      valid_from: r.valid_from,
    })),
  });
  const { save, failure, errors } = useSaver();
  const body = () => ({
    legal_entity_id: form.legal_entity_id || null,
    code: form.code,
    name_en: form.name_en,
    name_ar: form.name_ar,
    rates: form.rates.map((r) => ({ rate_bp: Math.round(Number(r.rate) * 100), valid_from: r.valid_from })),
  });
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={code ? t('finance.editTaxCode') : t('finance.newTaxCode')}
      description={t('finance.ratesHelp')}
    >
      <form
        className="flex flex-col gap-4"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void save(
            () =>
              code
                ? api.PUT('/api/v1/finance/tax-codes/{tax_code_id}', {
                    params: { path: { tax_code_id: code.id } },
                    body: body(),
                  })
                : api.POST('/api/v1/finance/tax-codes', { body: body() }),
            onClose,
          );
        }}
      >
        {code ? null : (
          <SelectField
            id="tax-entity"
            label={t('finance.entity')}
            value={form.legal_entity_id}
            options={entities.map((e) => ({ value: e.id, label: e.name_en || e.name_ar }))}
            onChange={(e) => setForm({ ...form, legal_entity_id: e.target.value })}
          />
        )}
        <TextField
          id="tax-code"
          label={t('finance.code')}
          value={form.code}
          error={errors.code}
          onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })}
        />
        <TextField
          id="tax-name-en"
          label={t('catalogue.nameEn')}
          value={form.name_en}
          onChange={(e) => setForm({ ...form, name_en: e.target.value })}
        />
        <TextField
          id="tax-name-ar"
          label={t('catalogue.nameAr')}
          dir="rtl"
          value={form.name_ar}
          onChange={(e) => setForm({ ...form, name_ar: e.target.value })}
        />
        <fieldset className="flex flex-col gap-2">
          <legend className="font-medium">{t('finance.rates')}</legend>
          {form.rates.map((r, index) => (
            <div key={index} className="grid grid-cols-[1fr_1fr_auto] gap-2">
              <TextField
                id={`rate-${index}`}
                label={t('finance.ratePercent')}
                inputMode="decimal"
                value={r.rate}
                onChange={(e) =>
                  setForm({
                    ...form,
                    rates: form.rates.map((x, i) => (i === index ? { ...x, rate: e.target.value } : x)),
                  })
                }
              />
              <TextField
                id={`rate-${index}-from`}
                type="date"
                label={t('catalogue.validFrom')}
                value={r.valid_from}
                onChange={(e) =>
                  setForm({
                    ...form,
                    rates: form.rates.map((x, i) => (i === index ? { ...x, valid_from: e.target.value } : x)),
                  })
                }
              />
              <Button
                variant="ghost"
                compact
                className="self-end"
                aria-label={t('commercial.lines.remove', { n: index + 1 })}
                onClick={() => setForm({ ...form, rates: form.rates.filter((_, i) => i !== index) })}
              >
                <Icon name="close" />
              </Button>
            </div>
          ))}
          <Button
            className="self-start"
            onClick={() => setForm({ ...form, rates: [...form.rates, { rate: '', valid_from: '' }] })}
          >
            <Icon name="plus" />
            {t('finance.addRate')}
          </Button>
          {errors.rates ? (
            <p role="alert" className="text-danger">
              {errors.rates}
            </p>
          ) : null}
        </fieldset>
        <Failure message={failure} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit">
            {t('common.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** SOD-5: from which amount an invoice needs a second person. */
function InvoiceApprovalSection({ currency }: { currency: string }) {
  const { t } = useI18n();
  const settings = $api.useQuery('get', '/api/v1/invoices/settings');
  const [value, setValue] = useState<string | null>(null);
  const { save, failure, errors } = useSaver();
  if (!settings.data) return null;
  const stored = settings.data.approval_threshold_minor ?? null;
  const current = value ?? (stored === null ? '' : toMajor(stored, currency));
  return (
    <Section id="finance-approval" title={t('finance.approval')}>
      <p className="text-sm text-ink-muted">{t('finance.approvalHelp')}</p>
      <form
        className="flex flex-wrap items-end gap-2"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          const amount = current.trim() ? toMinor(current, currency) : null;
          void save(
            () => api.PUT('/api/v1/invoices/settings', { body: { approval_threshold_minor: amount } }),
            () => setValue(null),
          );
        }}
      >
        <TextField
          id="invoice-threshold"
          label={t('finance.approvalAbove', { currency })}
          inputMode="decimal"
          value={current}
          error={errors.approval_threshold_minor}
          onChange={(e) => setValue(e.target.value)}
        />
        <Button type="submit">{t('common.save')}</Button>
      </form>
      <Failure message={failure} />
    </Section>
  );
}

function FxDialog({ base, onClose }: { base: string; onClose: () => void }) {
  const { t } = useI18n();
  const [form, setForm] = useState({ currency: '', base_currency: base, rate: '', date: today(), source: '' });
  const { save, failure, errors } = useSaver();
  const field = (name: 'currency' | 'base_currency' | 'rate' | 'source', label: MessageKey) => (
    <TextField
      id={`fx-${name}`}
      label={t(label)}
      required
      value={form[name]}
      error={errors[name]}
      {...(name === 'rate' ? { inputMode: 'decimal' as const } : {})}
      onChange={(e) => setForm({ ...form, [name]: e.target.value })}
    />
  );
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t('finance.fx.newRate')}
      description={t('finance.fx.ratesHelp')}
    >
      <form
        className="flex flex-col gap-4"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          const rate = form.rate.replace('٫', '.').trim() || '0';
          void save(() => api.POST('/api/v1/finance/fx-rates', { body: { ...form, rate } }), onClose);
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          {field('currency', 'finance.fx.currency')}
          {field('base_currency', 'finance.fx.inCurrency')}
          {field('rate', 'finance.fx.rate')}
          <TextField
            id="fx-date"
            type="date"
            label={t('finance.fx.rateDate')}
            required
            value={form.date}
            error={errors.date}
            onChange={(e) => setForm({ ...form, date: e.target.value })}
          />
        </div>
        {field('source', 'finance.fx.rateSource')}
        <Failure message={failure} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" variant="primary">
            {t('common.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function FxSection({ base }: { base: string }) {
  const { t, date, number } = useI18n();
  const rates = $api.useQuery('get', '/api/v1/finance/fx-rates', { params: { query: {} } });
  const [adding, setAdding] = useState(false);
  return (
    <Section
      id="finance-fx"
      title={t('finance.fx.rates')}
      action={
        <Button onClick={() => setAdding(true)}>
          <Icon name="plus" />
          {t('finance.fx.newRate')}
        </Button>
      }
    >
      <p className="text-sm text-ink-muted">{t('finance.fx.ratesHelp')}</p>
      <ul className="flex flex-col divide-y divide-line">
        {(rates.data ?? []).slice(0, 10).map((r) => (
          <li key={r.id} className="flex flex-wrap justify-between gap-2 py-2">
            <bdi className="ns-tabular">
              1 {r.currency} = {number(Number(r.rate), { maximumFractionDigits: 8 })} {r.base_currency}
            </bdi>
            <span className="text-sm text-ink-muted">
              {date(r.date)} · <bdi>{r.source}</bdi>
            </span>
          </li>
        ))}
      </ul>
      {adding ? <FxDialog base={base} onClose={() => setAdding(false)} /> : null}
    </Section>
  );
}

export function FinanceSettingsPage() {
  const f = useI18n();
  const { t, date } = f;
  const entities = $api.useQuery('get', '/api/v1/finance/legal-entities');
  const codes = $api.useQuery('get', '/api/v1/finance/tax-codes', { params: { query: {} } });
  const [entity, setEntity] = useState<Entity | null | 'new'>(null);
  const [code, setCode] = useState<TaxCode | null | 'new'>(null);
  const [registering, setRegistering] = useState<Entity | null>(null);
  const profiles = $api.useQuery('get', '/api/v1/finance/e-invoicing');
  const profile = (e: Entity) => profiles.data?.find((p) => p.legal_entity_id === e.id);
  const base = (entities.data ?? []).find((e) => e.is_default)?.base_currency ?? 'EGP';
  return (
    <>
      <h1 className="mb-6 text-heading-lg font-semibold">{t('finance.title')}</h1>
      <div className="flex flex-col gap-6">
        <Section
          id="finance-entities"
          title={t('finance.entities')}
          action={
            <Button onClick={() => setEntity('new')}>
              <Icon name="plus" />
              {t('finance.newEntity')}
            </Button>
          }
        >
          <p className="text-sm text-ink-muted">{t('finance.entitiesHelp')}</p>
          <ul className="flex flex-col divide-y divide-line">
            {(entities.data ?? []).map((e) => (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span>
                  <bdi className="font-medium">{e.name_en || e.name_ar}</bdi>
                  <span className="ms-2 text-sm text-ink-muted">
                    <bdi className="ns-code">{e.prefix}</bdi> · {e.country} · {e.base_currency}
                    {e.is_default ? ` · ${t('finance.default')}` : ''}
                    {profile(e)?.enabled ? ` · ${t('einvoice.on')}` : ''}
                  </span>
                </span>
                <span className="flex gap-2">
                  {e.country === 'EG' && e.base_currency === 'EGP' && profiles.data ? (
                    <Button compact onClick={() => setRegistering(e)}>
                      {t('einvoice.title')}
                    </Button>
                  ) : null}
                  <Button compact onClick={() => setEntity(e)}>
                    <Icon name="edit" />
                    {t('client.edit')}
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        </Section>
        <Section
          id="finance-tax"
          title={t('finance.taxCodes')}
          action={
            (entities.data ?? []).length ? (
              <Button onClick={() => setCode('new')}>
                <Icon name="plus" />
                {t('finance.newTaxCode')}
              </Button>
            ) : null
          }
        >
          <ul className="flex flex-col divide-y divide-line">
            {(codes.data ?? []).map((c) => (
              <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span>
                  <bdi className="ns-code font-medium">{c.code}</bdi>{' '}
                  <bdi>{f.locale === 'ar' ? c.name_ar || c.name_en : c.name_en || c.name_ar}</bdi>
                  <span className="ms-2 text-sm text-ink-muted">
                    {c.rates
                      .map((r) => `${percent(r.rate_bp, f)} ${t('finance.from', { date: date(r.valid_from) })}`)
                      .join(' · ')}
                  </span>
                </span>
                <Button compact onClick={() => setCode(c)}>
                  <Icon name="edit" />
                  {t('client.edit')}
                </Button>
              </li>
            ))}
          </ul>
        </Section>
        <FxSection base={base} />
        <InvoiceApprovalSection currency={base} />
      </div>
      {entity ? <EntityDialog entity={entity === 'new' ? null : entity} onClose={() => setEntity(null)} /> : null}
      {registering ? (
        <EInvoicingDialog entity={registering} profile={profile(registering)} onClose={() => setRegistering(null)} />
      ) : null}
      {code ? (
        <TaxCodeDialog
          code={code === 'new' ? null : code}
          entities={entities.data ?? []}
          onClose={() => setCode(null)}
        />
      ) : null}
    </>
  );
}
