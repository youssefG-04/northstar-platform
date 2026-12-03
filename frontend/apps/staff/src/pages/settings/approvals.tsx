/**
 * Leave types and approval chains (S1.2). Both are effective-dated: entitlements and chains in force never change;
 * a new version starts on a future date (FR-TEN-04).
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Icon, SelectField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { unitName } from '../org/structure';

type Chain = Schemas['ChainOut'];
const RULES = ['manager', 'team_lead', 'department_head', 'role:hr_manager', 'role:owner', 'role:finance_manager'];

function ruleLabel(rule: string, t: ReturnType<typeof useI18n>['t']): string {
  if (rule.startsWith('permission:')) return t('chains.rule.permission');
  return t(`chains.rule.${rule.replace(':', '_')}` as MessageKey);
}

function ChainEditor({ requestType, onDone }: { requestType: string; onDone: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [validFrom, setValidFrom] = useState('');
  const [steps, setSteps] = useState([{ rule: 'manager', alternative: 'team_lead', minDays: '', sla: '48' }]);
  const [failure, setFailure] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    try {
      await api.POST('/api/v1/approvals/chains', {
        body: {
          request_type: requestType,
          valid_from: validFrom ? new Date(`${validFrom}T00:00:00`).toISOString() : '',
          steps: steps.map((s) => ({
            rules: s.alternative ? [s.rule, s.alternative] : [s.rule],
            when: s.minDays ? [{ field: 'days', op: 'gt' as const, value: Number(s.minDays) }] : [],
            sla_hours: s.sla ? Number(s.sla) : null,
          })),
        },
      });
      await queryClient.invalidateQueries();
      onDone();
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  const options = [{ value: '', label: '—' }, ...RULES.map((r) => ({ value: r, label: ruleLabel(r, t) }))];
  return (
    <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-3 border-t border-line pt-3" noValidate>
      <TextField
        id={`chain-${requestType}-from`}
        type="date"
        label={t('chains.startsOn')}
        className="max-w-xs"
        value={validFrom}
        onChange={(e) => setValidFrom(e.target.value)}
      />
      <ol className="flex flex-col gap-3">
        {steps.map((s, i) => (
          <li key={i} className="grid gap-2 rounded-md border border-line p-3 sm:grid-cols-[1fr_1fr_8rem_8rem_auto]">
            <SelectField
              id={`chain-${requestType}-${i}-rule`}
              label={t('chains.approver', { n: i + 1 })}
              value={s.rule}
              options={options.slice(1)}
              onChange={(e) => setSteps(steps.map((x, j) => (j === i ? { ...x, rule: e.target.value } : x)))}
            />
            <SelectField
              id={`chain-${requestType}-${i}-alt`}
              label={t('chains.otherwise')}
              value={s.alternative}
              options={options}
              onChange={(e) => setSteps(steps.map((x, j) => (j === i ? { ...x, alternative: e.target.value } : x)))}
            />
            <TextField
              id={`chain-${requestType}-${i}-days`}
              inputMode="numeric"
              label={t('chains.overDays')}
              value={s.minDays}
              onChange={(e) => setSteps(steps.map((x, j) => (j === i ? { ...x, minDays: e.target.value } : x)))}
            />
            <TextField
              id={`chain-${requestType}-${i}-sla`}
              inputMode="numeric"
              label={t('chains.sla')}
              value={s.sla}
              onChange={(e) => setSteps(steps.map((x, j) => (j === i ? { ...x, sla: e.target.value } : x)))}
            />
            <Button
              variant="ghost"
              compact
              className="self-end"
              aria-label={t('chains.removeStep', { n: i + 1 })}
              onClick={() => setSteps(steps.filter((_, j) => j !== i))}
            >
              <Icon name="close" />
            </Button>
          </li>
        ))}
      </ol>
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button
          onClick={() => setSteps([...steps, { rule: 'role:hr_manager', alternative: '', minDays: '', sla: '' }])}
        >
          <Icon name="plus" />
          {t('chains.addStep')}
        </Button>
        <Button variant="primary" type="submit">
          {t('chains.save')}
        </Button>
      </div>
    </form>
  );
}

function ChainCard({ chains }: { chains: Chain[] }) {
  const { t, locale, date } = useI18n();
  const [editing, setEditing] = useState(false);
  const first = chains[0];
  if (!first) return null;
  return (
    <section
      aria-labelledby={`chain-${first.request_type}`}
      className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={`chain-${first.request_type}`} className="text-heading-sm font-semibold">
          {locale === 'ar' ? first.title_ar : first.title_en}
        </h2>
        {!editing ? <Button onClick={() => setEditing(true)}>{t('chains.newVersion')}</Button> : null}
      </div>
      <ul className="flex flex-col gap-2">
        {chains
          .filter((c) => c.in_force)
          .map((c) => (
            <li key={c.id} className="flex flex-col gap-1">
              <span className="text-sm text-ink-muted">{t('chains.from', { date: date(c.valid_from) })}</span>
              <ol className="flex flex-wrap gap-2">
                {c.steps.map((s, i) => (
                  <li key={i} className="rounded-md border border-line px-2 py-1 text-sm">
                    {i + 1}. {s.rules.map((r) => ruleLabel(r, t)).join(` ${t('chains.or')} `)}
                    {s.when?.length ? ` · ${t('chains.when', { days: s.when[0]?.value ?? 0 })}` : ''}
                  </li>
                ))}
              </ol>
            </li>
          ))}
      </ul>
      {editing ? <ChainEditor requestType={first.request_type} onDone={() => setEditing(false)} /> : null}
    </section>
  );
}

export function ApprovalSettingsPage() {
  const { t, locale } = useI18n();
  const chains = $api.useQuery('get', '/api/v1/approvals/chains');
  const types = $api.useQuery('get', '/api/v1/leave/types');
  const grouped = new Map<string, Chain[]>();
  for (const c of chains.data ?? []) grouped.set(c.request_type, [...(grouped.get(c.request_type) ?? []), c]);
  return (
    <>
      <h1 className="mb-2 text-heading-lg font-semibold">{t('chains.title')}</h1>
      <p className="mb-6 text-ink-secondary">{t('chains.help')}</p>
      <div className="flex flex-col gap-6">
        {[...grouped.values()].map((list) => (
          <ChainCard key={list[0]?.request_type} chains={list} />
        ))}
        <section
          aria-labelledby="leave-types"
          className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5"
        >
          <h2 id="leave-types" className="text-heading-sm font-semibold">
            {t('leave.types')}
          </h2>
          <ul className="flex flex-col divide-y divide-line">
            {(types.data ?? []).map((lt) => {
              const tiers = lt.policies.at(-1)?.tiers ?? [];
              return (
                <li key={lt.id} className="flex flex-col gap-1 py-2">
                  <span className="font-medium">
                    <bdi>{unitName(lt, locale)}</bdi>
                    {lt.paid ? '' : ` · ${t('leave.unpaid')}`}
                  </span>
                  <span className="text-sm text-ink-secondary">
                    {tiers.length
                      ? tiers
                          .map((tier) =>
                            t(tier.age ? 'leave.tierAge' : 'leave.tierYears', {
                              days: Number(tier.days),
                              years: Number(tier.years ?? 0),
                              age: Number(tier.age ?? 0),
                            }),
                          )
                          .join(locale === 'ar' ? '، ' : ', ')
                      : t('leave.noEntitlement')}
                  </span>
                  {lt.legal_note ? (
                    <span className="text-sm text-ink-secondary">
                      {t(`leave.legal.${lt.legal_note}` as MessageKey)}
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </section>
      </div>
    </>
  );
}
