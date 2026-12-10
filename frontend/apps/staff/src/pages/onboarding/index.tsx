/**
 * The onboarding wizard (S-02; workflow 2.5, journey J1; S1.12 part 4), for whoever manages the organization's settings.
 * Five steps, each done or skipped, then a review that finishes the setup:
 * 1. the legal entity (found done once one exists; made in Settings, Finance);
 * 2. a template pack: a starting catalogue of services, roles, deliverable types and project templates, previewed and
 *    applied once (anything already there with the same name is reused);
 * 3. importing clients and contacts from CSV (the same check-then-import dialog as the clients list);
 * 4. inviting the team (found done once someone is invited; done in Settings, Members);
 * 5. integrations, which come in a later release, so this step can only be skipped.
 * The review shows the activation checklist: a first approved timesheet week, invoice from an agreement and client
 * approval.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, ErrorState, Icon, LoadingState, StatusBadge, type Tone } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { ImportDialog } from '../clients/import';

type Onboarding = Schemas['OnboardingOut'];
type Pack = Schemas['PackOut'];
type Named = Schemas['Named'];
type Mark = 'done' | 'skipped' | 'open';

export const STEPS = ['entity', 'pack', 'import', 'invites', 'integrations'] as const;
type StepKey = (typeof STEPS)[number];
type Shown = StepKey | 'review';
const QUERY = ['get', '/api/v1/onboarding'] as const;

const NAME: Record<Shown, MessageKey> = {
  entity: 'onboarding.step.entity',
  pack: 'onboarding.step.pack',
  import: 'onboarding.step.import',
  invites: 'onboarding.step.invites',
  integrations: 'onboarding.step.integrations',
  review: 'onboarding.step.review',
};
const MARK: Record<Mark, { label: MessageKey; tone: Tone }> = {
  done: { label: 'onboarding.mark.done', tone: 'success' },
  skipped: { label: 'onboarding.mark.skipped', tone: 'neutral' },
  open: { label: 'onboarding.mark.open', tone: 'info' },
};
const ACTIVATION: Record<keyof Onboarding['activation'], MessageKey> = {
  approved_week: 'onboarding.activation.approvedWeek',
  agreement_invoice: 'onboarding.activation.agreementInvoice',
  client_approval: 'onboarding.activation.clientApproval',
};

const markOf = (o: Onboarding, step: StepKey): Mark => o.steps[step] ?? 'open';
export const stepsDone = (o: Onboarding) => STEPS.filter((s) => markOf(o, s) !== 'open').length;

/** Saves a change and refreshes the wizard; a refusal is shown where the person acted. */
function useChange() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const run = async (change: () => Promise<unknown>) => {
    setBusy(true);
    setFailure(null);
    try {
      await change();
      await queryClient.invalidateQueries({ queryKey: QUERY });
      return true;
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, failure, run };
}

function Failure({ message }: { message: string | null }) {
  return message ? (
    <p role="alert" className="text-danger">
      {message}
    </p>
  ) : null;
}

function StepActions({
  step,
  o,
  onNext,
  done = false,
  lead = null,
}: {
  step: StepKey;
  o: Onboarding;
  onNext: () => void;
  done?: boolean;
  lead?: ReactNode;
}) {
  const { t } = useI18n();
  const { busy, failure, run } = useChange();
  const mark = markOf(o, step);
  const put = (value: Mark) =>
    void run(() =>
      api.PUT('/api/v1/onboarding/steps/{step}', { params: { path: { step } }, body: { mark: value } }),
    ).then((ok) => {
      if (ok && value !== 'open') onNext();
    });
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2">
        {lead}
        {done && mark === 'open' ? (
          <Button variant="primary" busy={busy} onClick={() => put('done')}>
            {t('onboarding.markDone')}
          </Button>
        ) : null}
        {mark === 'open' ? (
          <Button busy={busy} onClick={() => put('skipped')}>
            {t('onboarding.skip')}
          </Button>
        ) : (
          <Button variant="primary" onClick={onNext}>
            {t('onboarding.next')}
          </Button>
        )}
        {mark === 'skipped' || (done && mark === 'done') ? (
          <Button variant="ghost" busy={busy} onClick={() => put('open')}>
            {t('onboarding.reopen')}
          </Button>
        ) : null}
      </div>
      <Failure message={failure} />
    </div>
  );
}

function Found({ found, text }: { found: boolean; text: string }) {
  return (
    <p className="flex items-center gap-2">
      <Icon name={found ? 'checkCircle' : 'circleDashed'} className={found ? 'text-success' : 'text-ink-muted'} />
      {text}
    </p>
  );
}

function EntityStep({ o, onNext }: { o: Onboarding; onNext: () => void }) {
  const { t } = useI18n();
  return (
    <>
      <p className="max-w-prose text-ink-secondary">{t('onboarding.entity.help')}</p>
      <Found
        found={o.steps.entity === 'done'}
        text={t(o.steps.entity === 'done' ? 'onboarding.entity.found' : 'onboarding.entity.none')}
      />
      <p>
        <Button asChild>
          <Link to="/settings/finance">{t('onboarding.entity.open')}</Link>
        </Button>
      </p>
      <StepActions step="entity" o={o} onNext={onNext} />
    </>
  );
}

function List({ title, items }: { title: string; items: Named[] }) {
  const { locale } = useI18n();
  return (
    <div className="flex flex-col gap-1">
      <h4 className="font-medium">{title}</h4>
      <ul className="list-disc ps-5 text-ink-secondary">
        {items.map((item) => (
          <li key={item.en}>{locale === 'ar' ? item.ar : item.en}</li>
        ))}
      </ul>
    </div>
  );
}

function PackStep({ o, onNext }: { o: Onboarding; onNext: () => void }) {
  const { t, locale, date } = useI18n();
  const [chosen, setChosen] = useState<Pack['key']>(o.pack || 'social');
  const { busy, failure, run } = useChange();
  const named = (p: Pack) => (locale === 'ar' ? p.name_ar : p.name_en);
  const applied = o.packs.find((p) => p.key === o.pack);
  if (applied && o.pack_applied_at) {
    const c = o.created;
    return (
      <>
        <p className="flex items-center gap-2">
          <Icon name="checkCircle" className="text-success" />
          {t('onboarding.pack.applied', {
            pack: named(applied),
            date: date(o.pack_applied_at, { dateStyle: 'long' }),
          })}
        </p>
        <ul className="list-disc ps-5 text-ink-secondary">
          <li>{t('onboarding.pack.services', { count: c.services ?? 0 })}</li>
          <li>{t('onboarding.pack.templates', { count: c.templates ?? 0 })}</li>
          <li>{t('onboarding.pack.jobRoles', { count: c.job_roles ?? 0 })}</li>
          <li>{t('onboarding.pack.types', { count: c.deliverable_types ?? 0 })}</li>
          <li>{t('onboarding.pack.positions', { count: c.positions ?? 0 })}</li>
          <li>{t('onboarding.pack.skills', { count: c.skills ?? 0 })}</li>
        </ul>
        <p className="max-w-prose text-sm text-ink-muted">{t('onboarding.pack.edit')}</p>
        <p>
          <Button variant="primary" onClick={onNext}>
            {t('onboarding.next')}
          </Button>
        </p>
      </>
    );
  }
  const pack = o.packs.find((p) => p.key === chosen) ?? o.packs[0];
  const apply = () =>
    void run(() => api.POST('/api/v1/onboarding/pack', { body: { pack: chosen } })).then((ok) => {
      if (ok) onNext();
    });
  return (
    <>
      <p className="max-w-prose text-ink-secondary">{t('onboarding.pack.help')}</p>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 font-medium">{t('onboarding.pack.choose')}</legend>
        {o.packs.map((p) => (
          <label
            key={p.key}
            className="flex cursor-pointer items-start gap-3 rounded-md border border-line p-3 has-[:checked]:border-brand"
          >
            <input
              type="radio"
              name="pack"
              value={p.key}
              checked={chosen === p.key}
              onChange={() => setChosen(p.key)}
              className="mt-1"
            />
            <span className="flex flex-col">
              <span className="font-medium">{named(p)}</span>
              <span className="text-ink-secondary">{locale === 'ar' ? p.description_ar : p.description_en}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {pack ? (
        <section aria-labelledby="pack-preview" className="flex flex-col gap-3 rounded-md bg-subtle p-4">
          <h3 id="pack-preview" className="font-semibold">
            {t('onboarding.pack.preview', { pack: named(pack) })}
          </h3>
          <div className="grid gap-4 sm:grid-cols-3">
            <List title={t('onboarding.pack.servicesTitle')} items={pack.services} />
            <List title={t('onboarding.pack.rolesTitle')} items={pack.roles} />
            <List title={t('onboarding.pack.typesTitle')} items={pack.deliverable_types} />
          </div>
          <p className="max-w-prose text-sm text-ink-muted">
            {t('onboarding.pack.templatesNote', { count: pack.templates })}
          </p>
        </section>
      ) : null}
      <p className="max-w-prose text-sm text-ink-muted">{t('onboarding.pack.once')}</p>
      <Failure message={failure} />
      <StepActions
        step="pack"
        o={o}
        onNext={onNext}
        lead={
          <Button variant="primary" busy={busy} onClick={apply}>
            {t('onboarding.pack.apply')}
          </Button>
        }
      />
    </>
  );
}

function ImportStep({ o, onNext }: { o: Onboarding; onNext: () => void }) {
  const { t } = useI18n();
  const { can } = useAuth();
  const [importing, setImporting] = useState<'companies' | 'contacts' | null>(null);
  return (
    <>
      <p className="max-w-prose text-ink-secondary">{t('onboarding.import.help')}</p>
      {can('crm.companies:manage') ? (
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => setImporting('companies')}>
            <Icon name="upload" />
            {t('onboarding.import.companies')}
          </Button>
          <Button onClick={() => setImporting('contacts')}>
            <Icon name="upload" />
            {t('onboarding.import.contacts')}
          </Button>
        </div>
      ) : (
        <p className="text-ink-muted">{t('onboarding.import.notAllowed')}</p>
      )}
      <ImportDialog entity={importing} onClose={() => setImporting(null)} />
      <StepActions step="import" o={o} onNext={onNext} done />
    </>
  );
}

function InvitesStep({ o, onNext }: { o: Onboarding; onNext: () => void }) {
  const { t } = useI18n();
  return (
    <>
      <p className="max-w-prose text-ink-secondary">{t('onboarding.invites.help')}</p>
      <Found
        found={o.steps.invites === 'done'}
        text={t(o.steps.invites === 'done' ? 'onboarding.invites.found' : 'onboarding.invites.none')}
      />
      <p>
        <Button asChild>
          <Link to="/settings/members">{t('onboarding.invites.open')}</Link>
        </Button>
      </p>
      <StepActions step="invites" o={o} onNext={onNext} />
    </>
  );
}

function IntegrationsStep({ o, onNext }: { o: Onboarding; onNext: () => void }) {
  const { t } = useI18n();
  return (
    <>
      <p className="max-w-prose text-ink-secondary">{t('onboarding.integrations.help')}</p>
      <StepActions step="integrations" o={o} onNext={onNext} />
    </>
  );
}

function Activation({ o }: { o: Onboarding }) {
  const { t } = useI18n();
  return (
    <section aria-labelledby="activation" className="flex flex-col gap-2">
      <h3 id="activation" className="font-semibold">
        {t('onboarding.activation')}
      </h3>
      <p className="max-w-prose text-ink-secondary">{t('onboarding.activation.help')}</p>
      <ul className="flex flex-col gap-2">
        {(Object.keys(ACTIVATION) as (keyof Onboarding['activation'])[]).map((key) => (
          <li key={key} className="flex flex-wrap items-center gap-2">
            <StatusBadge
              tone={o.activation[key] ? 'success' : 'neutral'}
              label={t(o.activation[key] ? 'onboarding.activation.yes' : 'onboarding.activation.no')}
            />
            {t(ACTIVATION[key])}
          </li>
        ))}
      </ul>
    </section>
  );
}

function ReviewStep({ o, onGo }: { o: Onboarding; onGo: (step: Shown) => void }) {
  const { t, date } = useI18n();
  const { busy, failure, run } = useChange();
  const open = STEPS.filter((s) => markOf(o, s) === 'open');
  return (
    <>
      {o.finished_at ? (
        <p className="flex items-center gap-2">
          <Icon name="checkCircle" className="text-success" />
          {t('onboarding.finishedOn', { date: date(o.finished_at, { dateStyle: 'long' }) })}
        </p>
      ) : (
        <p className="max-w-prose text-ink-secondary">
          {open.length ? t('onboarding.review.open', { count: open.length }) : t('onboarding.review.ready')}
        </p>
      )}
      <ul className="flex flex-col gap-2">
        {STEPS.map((s) => (
          <li key={s} className="flex flex-wrap items-center gap-2">
            <StatusBadge tone={MARK[markOf(o, s)].tone} label={t(MARK[markOf(o, s)].label)} />
            <button type="button" className="text-brand-text underline" onClick={() => onGo(s)}>
              {t(NAME[s])}
            </button>
          </li>
        ))}
      </ul>
      {o.finished_at ? (
        <p>
          <Button asChild variant="primary">
            <Link to="/">{t('onboarding.home')}</Link>
          </Button>
        </p>
      ) : (
        <div className="flex flex-col gap-2">
          <p>
            <Button
              variant="primary"
              busy={busy}
              disabled={open.length > 0}
              onClick={() => void run(() => api.POST('/api/v1/onboarding/finish'))}
            >
              {t('onboarding.finish')}
            </Button>
          </p>
          <Failure message={failure} />
        </div>
      )}
      <Activation o={o} />
    </>
  );
}

export function OnboardingPage() {
  const { t, number } = useI18n();
  const query = $api.useQuery('get', '/api/v1/onboarding');
  const [shown, setShown] = useState<Shown | null>(null);
  if (query.isPending) return <LoadingState label={t('onboarding.title')} />;
  if (query.isError)
    return (
      <ErrorState message={problemMessage(query.error, t('state.error.title'))} onRetry={() => void query.refetch()} />
    );
  const o = query.data;
  const first = o.finished_at ? 'review' : (STEPS.find((s) => markOf(o, s) === 'open') ?? 'review');
  const current: Shown = shown ?? first;
  const order: Shown[] = [...STEPS, 'review'];
  const index = order.indexOf(current);
  const next = () => setShown(order[Math.min(index + 1, order.length - 1)] ?? 'review');
  const body = {
    entity: <EntityStep o={o} onNext={next} />,
    pack: <PackStep o={o} onNext={next} />,
    import: <ImportStep o={o} onNext={next} />,
    invites: <InvitesStep o={o} onNext={next} />,
    integrations: <IntegrationsStep o={o} onNext={next} />,
    review: <ReviewStep o={o} onGo={setShown} />,
  }[current];
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-2 text-heading-lg font-semibold">{t('onboarding.title')}</h1>
        <p className="max-w-prose text-ink-secondary">{t('onboarding.help')}</p>
      </div>
      <div className="flex flex-col gap-6 md:flex-row">
        <nav aria-label={t('onboarding.steps')} className="md:w-64 md:shrink-0">
          <ol className="flex flex-col gap-1">
            {order.map((s, i) => (
              <li key={s}>
                <button
                  type="button"
                  aria-current={s === current ? 'step' : undefined}
                  onClick={() => setShown(s)}
                  className={
                    s === current
                      ? 'flex w-full items-center gap-2 rounded-md bg-subtle px-3 py-2 text-start font-medium'
                      : 'flex w-full items-center gap-2 rounded-md px-3 py-2 text-start text-ink-secondary hover:bg-hover'
                  }
                >
                  <span className="ns-tabular w-5 text-center" aria-hidden="true">
                    {s !== 'review' && markOf(o, s) !== 'open' ? <Icon name="check" size={16} /> : number(i + 1)}
                  </span>
                  <span className="flex-1">{t(NAME[s])}</span>
                  {s !== 'review' ? <span className="sr-only">{t(MARK[markOf(o, s)].label)}</span> : null}
                </button>
              </li>
            ))}
          </ol>
        </nav>
        <section aria-labelledby="onboarding-step" className="flex min-w-0 flex-1 flex-col gap-4">
          <h2 id="onboarding-step" className="text-heading-md font-semibold">
            {t('onboarding.stepOf', { n: number(index + 1), total: number(order.length), name: t(NAME[current]) })}
          </h2>
          {body}
        </section>
      </div>
    </div>
  );
}
