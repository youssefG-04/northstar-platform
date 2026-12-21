/**
 * The AI panel (S-14; S1.11 part 1, FR-AI-01): an end-side drawer on every page. Answers separate facts,
 * calculations, predictions and recommendations; each statement links to the records it rests on (source chips).
 * Statements whose numbers could not be traced to a source are left out by the server and counted here. When AI is
 * off, at its monthly limit or unreachable, the panel says so; it never shows a made-up answer.
 *
 * Part 2: changes the assistant prepared (proposals) appear under its answer with what they would change. Nothing
 * changes until the person confirms; confirming runs it with their rights, and a refusal says why. Earlier
 * conversations are listed when the panel is empty: open one to carry on, or forget it.
 *
 * A question is answered by a worker, not by the request that asks it: asking returns the turn as "pending", and the
 * panel reads the conversation again until the answer is there (`answered`).
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Drawer, EmptyState, Icon, LoadingState, TextAreaField } from '@northstar/ui';
import { Link, useLocation } from '@tanstack/react-router';
import { useQueryClient } from '@tanstack/react-query';
import { createContext, useContext, useMemo, useState, type FormEvent, type ReactNode } from 'react';

import { problemMessage } from './forms';

type Turn = Schemas['AiTurnOut'];
type Statement = Schemas['AiStatementOut'];
type Calculation = Schemas['AiCalculationOut'];
type Source = Schemas['AiSourceOut'];
type Proposal = Schemas['AiProposalOut'];
type Change = Schemas['AiChangeOut'];

const USE = 'ai.assistant:use';

interface Panel {
  available: boolean;
  open: (question?: string) => void;
  close: () => void; // following a link out of the panel closes it; the conversation stays for when it reopens
}

const PanelContext = createContext<Panel>({ available: false, open: () => undefined, close: () => undefined });

export const useAiPanel = (): Panel => useContext(PanelContext);

/** Holds the panel's open state for the whole shell, so any page (the home's "Ask AI") can open it. */
export function AiPanelProvider({ children }: { children: ReactNode }) {
  const { can, has } = useAuth();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState('');
  const available = can(USE) && has('ai'); // the plan may leave AI out (FR-TEN-03)
  const value = useMemo<Panel>(
    () => ({
      available,
      open: (question) => {
        setDraft(question ?? '');
        setOpen(true);
      },
      close: () => setOpen(false),
    }),
    [available],
  );
  return (
    <PanelContext.Provider value={value}>
      {children}
      {available ? <AiPanel open={open} onOpenChange={setOpen} draft={draft} /> : null}
    </PanelContext.Provider>
  );
}

/** The header button; it is there whether or not AI is on, and the panel explains the state. */
export function AskAiButton({ compact = true }: { compact?: boolean }) {
  const { t } = useI18n();
  const panel = useAiPanel();
  if (!panel.available) return null;
  return (
    <Button
      variant={compact ? 'ghost' : 'secondary'}
      compact={compact}
      aria-label={compact ? t('ai.ask') : undefined}
      onClick={() => panel.open()}
    >
      <Icon name="sparkles" size={18} />
      {compact ? null : t('ai.ask')}
    </Button>
  );
}

const TOOL_LABEL: Record<string, MessageKey> = {
  home_figures: 'ai.tool.home_figures',
  profitability: 'ai.tool.profitability',
  receivables: 'ai.tool.receivables',
  invoices: 'ai.tool.invoices',
  tasks: 'ai.tool.tasks',
  clients: 'ai.tool.clients',
  deals: 'ai.tool.deals',
  utilization: 'ai.tool.utilization',
  approvals_waiting: 'ai.tool.approvals_waiting',
  people: 'ai.tool.people',
  projects: 'ai.tool.projects',
  bookings: 'ai.tool.bookings',
  change_task: 'ai.tool.change_task',
  create_task: 'ai.tool.create_task',
  move_booking: 'ai.tool.move_booking',
  draft_expense: 'ai.tool.draft_expense',
  plan_follow_up: 'ai.tool.plan_follow_up',
};

const PROPOSAL_TITLE: Record<string, MessageKey> = {
  change_task: 'ai.proposal.change_task',
  create_task: 'ai.proposal.create_task',
  move_booking: 'ai.proposal.move_booking',
  draft_expense: 'ai.proposal.draft_expense',
  plan_follow_up: 'ai.proposal.plan_follow_up',
};

const FIELD: Record<string, MessageKey> = {
  title: 'ai.field.title',
  project: 'ai.field.project',
  assignee: 'ai.field.assignee',
  priority: 'ai.field.priority',
  due: 'ai.field.due',
  work: 'ai.field.work',
  person: 'ai.field.person',
  week_of: 'ai.field.week_of',
  hours: 'ai.field.hours',
  description: 'ai.field.description',
  category: 'ai.field.category',
  spent_on: 'ai.field.spent_on',
  amount: 'ai.field.amount',
  kind: 'ai.field.kind',
  subject: 'ai.field.subject',
  owner: 'ai.field.owner',
  notes: 'ai.field.notes',
};

const FAILURE: Record<Proposal['error'], MessageKey> = {
  '': 'ai.proposal.error.failed',
  changed: 'ai.proposal.error.changed',
  forbidden: 'ai.proposal.error.forbidden',
  gone: 'ai.proposal.error.gone',
  invalid: 'ai.proposal.error.invalid',
  failed: 'ai.proposal.error.failed',
};

const OUTCOME: Record<Turn['outcome'], MessageKey | null> = {
  answered: null,
  refused: 'ai.outcome.refused',
  limit: 'ai.outcome.limit',
  too_long: 'ai.outcome.too_long',
  unavailable: 'ai.outcome.unavailable',
  unanswered: 'ai.outcome.unanswered',
  pending: 'ai.thinking', // an earlier conversation opened while its last question is still being answered
};

const POLL_MS = 1500;
const GIVE_UP_MS = 12 * 60 * 1000; // past the longest an answer can take (backend answering.hold_seconds)

/** The turn once a worker has answered it: the conversation is read again until it is no longer pending. */
async function answered(turn: Turn): Promise<Turn> {
  const until = Date.now() + GIVE_UP_MS;
  let current = turn;
  while (current.outcome === 'pending') {
    if (Date.now() > until) throw new Error('timeout');
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    const { data } = await api.GET('/api/v1/ai/conversations/{conversation_id}', {
      params: { path: { conversation_id: turn.conversation_id } },
    });
    current = data?.turns.find((t) => t.id === turn.id) ?? current;
  }
  return current;
}

function SourceChips({ ids, sources }: { ids: string[]; sources: Source[] }) {
  const { t } = useI18n();
  const panel = useAiPanel();
  const cited = sources.filter((s) => ids.includes(s.id));
  if (!cited.length) return null;
  return (
    <span className="ms-1 inline-flex flex-wrap gap-1 align-middle">
      {cited.map((s) => {
        const label = t(TOOL_LABEL[s.tool] ?? 'ai.tool.other');
        return s.link ? (
          <Link
            key={s.id}
            to={s.link}
            onClick={panel.close}
            className="rounded-sm border border-line bg-surface px-1.5 text-xs text-brand-text hover:bg-hover"
            aria-label={t('ai.source', { id: s.id, name: label })}
          >
            {s.id} · {label}
          </Link>
        ) : (
          <span key={s.id} className="rounded-sm border border-line px-1.5 text-xs text-ink-secondary">
            {s.id} · {label}
          </span>
        );
      })}
    </span>
  );
}

function Statements({
  heading,
  items,
  sources,
}: {
  heading: string;
  items: Statement[] | undefined;
  sources: Source[];
}) {
  if (!items?.length) return null;
  return (
    <section className="flex flex-col gap-1">
      <h3 className="text-sm font-semibold text-ink-secondary">{heading}</h3>
      <ul className="flex list-disc flex-col gap-1 ps-5">
        {items.map((s, i) => (
          <li key={i} dir="auto">
            {s.text}
            <SourceChips ids={s.sources} sources={sources} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function useResult() {
  const { number, money } = useI18n();
  return (c: Calculation): string => {
    const value = Number(c.result);
    if (c.unit === 'money') return money(Math.round(value * 100), 'EGP');
    if (c.unit === 'percent') return number(value / 100, { style: 'percent', maximumFractionDigits: 1 });
    if (c.unit === 'count') return number(value, { maximumFractionDigits: 0 });
    return number(value, { maximumFractionDigits: 2 });
  };
}

function Calculations({ items, sources }: { items: Calculation[] | undefined; sources: Source[] }) {
  const { t } = useI18n();
  const result = useResult();
  if (!items?.length) return null;
  return (
    <section className="flex flex-col gap-1">
      <h3 className="text-sm font-semibold text-ink-secondary">{t('ai.calculations')}</h3>
      <ul className="flex flex-col gap-1">
        {items.map((c, i) => (
          <li key={i}>
            <span dir="auto">{c.label}</span>: <strong className="ns-tabular">{result(c)}</strong>
            <SourceChips ids={c.operands.map((o) => o.source)} sources={sources} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function Answer({ turn }: { turn: Turn }) {
  const { t } = useI18n();
  const outcome = OUTCOME[turn.outcome];
  const a = turn.answer;
  return (
    <div className="flex flex-col gap-3 rounded-md border border-line bg-surface p-3">
      {outcome ? (
        <p role="status" className="text-ink-secondary">
          {t(outcome)}
        </p>
      ) : (
        <>
          <Statements heading={t('ai.facts')} items={a.facts} sources={turn.sources} />
          <Calculations items={a.calculations} sources={turn.sources} />
          <Statements heading={t('ai.predictions')} items={a.predictions} sources={turn.sources} />
          <Statements heading={t('ai.recommendations')} items={a.recommendations} sources={turn.sources} />
          {a.not_found ? (
            <p dir="auto" className="text-ink-secondary">
              {a.not_found}
            </p>
          ) : null}
          {a.left_out ? <p className="text-sm text-ink-muted">{t('ai.leftOut', { count: a.left_out })}</p> : null}
        </>
      )}
    </div>
  );
}

function useShown() {
  const { t, date, money, number } = useI18n();
  return (kind: Change['kind'], value: string): string => {
    if (!value) return t('ai.change.none');
    switch (kind) {
      case 'date':
        return date(value, { dateStyle: 'medium' });
      case 'datetime':
        return date(value, { dateStyle: 'medium', timeStyle: 'short' });
      case 'priority':
        return t(`task.priority.${value}` as MessageKey);
      case 'category':
        return t(`expenses.category.${value}` as MessageKey);
      case 'activity':
        return t(`activity.kind.${value}` as MessageKey);
      case 'hours':
        return t('ai.change.hours', { hours: number(Number(value)) });
      case 'money': {
        const [amount = '0', currency = 'EGP'] = value.split(' ');
        return money(Math.round(Number(amount) * 100), currency);
      }
      default:
        return value;
    }
  };
}

function ProposalCard({ proposal, onDecided }: { proposal: Proposal; onDecided: (p: Proposal) => void }) {
  const { t, date } = useI18n();
  const panel = useAiPanel();
  const shown = useShown();
  const [busy, setBusy] = useState<'confirm' | 'dismiss' | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const titleId = `ai-proposal-${proposal.id}`;

  const decide = async (how: 'confirm' | 'dismiss') => {
    setBusy(how);
    setFailure(null);
    try {
      const path =
        how === 'confirm' ? '/api/v1/ai/proposals/{proposal_id}/confirm' : '/api/v1/ai/proposals/{proposal_id}/dismiss';
      const { data } = await api.POST(path, { params: { path: { proposal_id: proposal.id } } });
      if (data) onDecided(data);
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(null);
    }
  };

  return (
    <section
      aria-labelledby={titleId}
      className="flex flex-col gap-2 rounded-md border border-s-4 border-line border-s-brand bg-surface p-3"
    >
      <p className="text-xs font-medium text-ink-secondary">{t('ai.proposal.heading')}</p>
      <h3 id={titleId} dir="auto" className="font-semibold">
        {t(PROPOSAL_TITLE[proposal.tool] ?? 'ai.proposal.other', { name: proposal.subject })}
      </h3>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
        {proposal.changes.map((c) => {
          const label = FIELD[c.field];
          return (
            <div key={c.field} className="contents">
              <dt className="text-ink-secondary">{label ? t(label) : c.field}</dt>
              <dd dir="auto">
                {c.before ? (
                  <>
                    <del className="text-ink-muted">{shown(c.kind, c.before)}</del>
                    <Icon name="forward" size={14} className="mx-1 inline align-[-2px]" />
                  </>
                ) : null}
                <ins className="no-underline font-medium">{shown(c.kind, c.after)}</ins>
              </dd>
            </div>
          );
        })}
      </dl>
      {proposal.status === 'proposed' ? (
        <>
          {failure ? (
            <p role="alert" className="text-sm text-danger">
              {failure}
            </p>
          ) : null}
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="primary"
              compact
              busy={busy === 'confirm'}
              disabled={!!busy}
              onClick={() => void decide('confirm')}
            >
              {t('ai.proposal.confirm')}
            </Button>
            <Button
              variant="ghost"
              compact
              busy={busy === 'dismiss'}
              disabled={!!busy}
              onClick={() => void decide('dismiss')}
            >
              {t('ai.proposal.dismiss')}
            </Button>
            <span className="text-xs text-ink-muted">
              {t('ai.proposal.expires', {
                time: date(proposal.expires_at, { dateStyle: 'medium', timeStyle: 'short' }),
              })}
            </span>
          </div>
        </>
      ) : (
        <p
          role="status"
          className={proposal.status === 'failed' ? 'text-sm text-danger' : 'text-sm text-ink-secondary'}
        >
          {proposal.status === 'done' ? (
            <>
              {t('ai.proposal.done')}{' '}
              {proposal.link ? (
                <Link to={proposal.link} onClick={panel.close} className="font-medium text-brand-text underline">
                  {t('ai.proposal.open')}
                </Link>
              ) : null}
            </>
          ) : proposal.status === 'failed' ? (
            t(FAILURE[proposal.error])
          ) : proposal.status === 'dismissed' ? (
            t('ai.proposal.dismissed')
          ) : (
            t('ai.proposal.expired')
          )}
        </p>
      )}
    </section>
  );
}

function Conversation({
  turns,
  waiting,
  onDecided,
}: {
  turns: Turn[];
  waiting: string | null;
  onDecided: (p: Proposal) => void;
}) {
  const { t } = useI18n();
  return (
    <ol className="flex flex-col gap-4" aria-label={t('ai.conversation')}>
      {turns.map((turn) => (
        <li key={turn.id} className="flex flex-col gap-2">
          <p dir="auto" className="self-end rounded-md bg-brand-subtle px-3 py-2 text-ink">
            <span className="sr-only">{t('ai.you')}: </span>
            {turn.question}
          </p>
          <Answer turn={turn} />
          {turn.proposals.map((p) => (
            <ProposalCard key={p.id} proposal={p} onDecided={onDecided} />
          ))}
        </li>
      ))}
      {waiting ? (
        <li className="flex flex-col gap-2">
          <p dir="auto" className="self-end rounded-md bg-brand-subtle px-3 py-2 text-ink">
            {waiting}
          </p>
          <p className="text-ink-secondary">{t('ai.thinking')}</p>
        </li>
      ) : null}
    </ol>
  );
}

/** The person's earlier conversations (at most 30, newest first): open one to carry on, or forget it. */
function Earlier({ onOpen }: { onOpen: (turns: Turn[]) => void }) {
  const { t, date } = useI18n();
  const queryClient = useQueryClient();
  const list = $api.useQuery('get', '/api/v1/ai/conversations');
  const [asking, setAsking] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  if (!list.data?.length) return null;

  const open = async (id: string) => {
    setBusy(id);
    setFailure(null);
    try {
      const { data } = await api.GET('/api/v1/ai/conversations/{conversation_id}', {
        params: { path: { conversation_id: id } },
      });
      if (data) onOpen(data.turns);
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(null);
    }
  };
  const forget = async (id: string) => {
    setBusy(id);
    setFailure(null);
    try {
      await api.DELETE('/api/v1/ai/conversations/{conversation_id}', { params: { path: { conversation_id: id } } });
      setAsking(null);
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/ai/conversations'] });
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(null);
    }
  };

  return (
    <section aria-labelledby="ai-earlier" className="mt-6 flex flex-col gap-2">
      <h3 id="ai-earlier" className="text-sm font-semibold text-ink-secondary">
        {t('ai.earlier.title')}
      </h3>
      {failure ? (
        <p role="alert" className="text-sm text-danger">
          {failure}
        </p>
      ) : null}
      <ul className="flex flex-col divide-y divide-line">
        {list.data.map((c) => (
          <li key={c.id} className="flex items-center gap-2 py-1">
            {asking === c.id ? (
              <div
                role="group"
                aria-label={t('ai.earlier.forgetOne', { title: c.title })}
                className="flex flex-1 flex-col gap-2 py-1"
              >
                <p dir="auto" className="text-sm text-ink">
                  {t('ai.earlier.confirm', { title: c.title })}
                </p>
                <div className="flex gap-2">
                  <Button variant="danger" compact busy={busy === c.id} onClick={() => void forget(c.id)}>
                    {t('ai.earlier.forget')}
                  </Button>
                  <Button variant="ghost" compact disabled={busy === c.id} onClick={() => setAsking(null)}>
                    {t('ai.earlier.keep')}
                  </Button>
                </div>
              </div>
            ) : (
              <>
                <button
                  type="button"
                  disabled={!!busy}
                  onClick={() => void open(c.id)}
                  className="flex min-w-0 flex-1 flex-col items-start rounded-md px-2 py-1 text-start hover:bg-hover disabled:opacity-60"
                >
                  <span dir="auto" className="w-full truncate text-ink">
                    {c.title}
                  </span>
                  <span className="text-xs text-ink-muted">
                    {date(c.updated_at, { dateStyle: 'medium', timeStyle: 'short' })}
                  </span>
                </button>
                <Button
                  variant="ghost"
                  compact
                  disabled={!!busy}
                  aria-label={t('ai.earlier.forgetOne', { title: c.title })}
                  onClick={() => setAsking(c.id)}
                >
                  <Icon name="trash" />
                </Button>
              </>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function AiPanel({ open, onOpenChange, draft }: { open: boolean; onOpenChange: (o: boolean) => void; draft: string }) {
  const { t, date, locale, number } = useI18n();
  const { can } = useAuth();
  const location = useLocation();
  const queryClient = useQueryClient();
  const status = $api.useQuery('get', '/api/v1/ai/status', {}, { enabled: open });
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState('');
  const [seeded, setSeeded] = useState('');
  const [waiting, setWaiting] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  if (open && draft !== seeded) {
    setSeeded(draft);
    setQuestion(draft);
  }
  const conversationId = turns.at(-1)?.conversation_id;

  const ask = async (event: FormEvent) => {
    event.preventDefault();
    const text = question.trim();
    if (!text || waiting) return;
    setFailure(null);
    setWaiting(text);
    setQuestion('');
    const body = {
      question: text,
      language: locale === 'ar' ? ('ar' as const) : ('en' as const),
      page: location.pathname,
    };
    try {
      const { data } = conversationId
        ? await api.POST('/api/v1/ai/conversations/{conversation_id}/messages', {
            params: { path: { conversation_id: conversationId } },
            body,
          })
        : await api.POST('/api/v1/ai/conversations', { body });
      if (data) {
        const turn = await answered(data);
        setTurns((prev) => [...prev, turn]);
      }
    } catch (error) {
      setQuestion(text);
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setWaiting(null);
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/ai/status'] });
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/ai/conversations'] });
    }
  };

  const s = status.data;
  const header = s ? (
    <p className="-mt-2 text-sm text-ink-secondary">
      {t(s.provider === 'claude' ? 'ai.provider.claude' : 'ai.provider.local', { model: s.model })}
      {can('org.settings:manage') && s.state !== 'off' ? (
        <span className="block">{t('ai.used', { used: number(s.used), cap: number(s.cap) })}</span>
      ) : null}
    </p>
  ) : null;

  let body: ReactNode;
  if (status.isPending) body = <LoadingState rows={3} label={t('state.loading')} />;
  else if (status.isError || !s)
    body = <p className="text-ink-secondary">{problemMessage(status.error, t('state.error.title'))}</p>;
  else if (s.state === 'off')
    body = (
      <EmptyState
        title={t('ai.off.title')}
        body={t(can('org.settings:manage') ? 'ai.off.owner' : 'ai.off.body')}
        action={
          can('org.settings:manage') ? (
            <Link
              to="/settings/ai"
              onClick={() => onOpenChange(false)}
              className="font-medium text-brand-text underline"
            >
              {t('ai.off.settings')}
            </Link>
          ) : undefined
        }
      />
    );
  else
    body = (
      <>
        <div className="min-h-0 flex-1 overflow-y-auto" aria-live="polite">
          {turns.length || waiting ? (
            <Conversation
              turns={turns}
              waiting={waiting}
              onDecided={(decided) =>
                setTurns((prev) =>
                  prev.map((turn) => ({
                    ...turn,
                    proposals: turn.proposals.map((p) => (p.id === decided.id ? decided : p)),
                  })),
                )
              }
            />
          ) : (
            <>
              <p className="text-ink-secondary">{t('ai.intro')}</p>
              <Earlier onOpen={setTurns} />
            </>
          )}
        </div>
        {s.state === 'over_cap' ? (
          <p role="status" className="rounded-md border border-line p-3 text-ink-secondary">
            {t('ai.overCap', { cap: s.cap, date: date(s.resets_on, { dateStyle: 'long' }) })}
          </p>
        ) : (
          <form onSubmit={(e) => void ask(e)} className="flex flex-col gap-2" noValidate>
            {failure ? (
              <p role="alert" className="text-sm text-danger">
                {failure}
              </p>
            ) : null}
            <TextAreaField
              id="ai-question"
              label={t('ai.question')}
              rows={3}
              maxLength={2000}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
            />
            <div className="flex items-center justify-between gap-2">
              <Button
                type="button"
                variant="ghost"
                compact
                disabled={!turns.length || !!waiting}
                onClick={() => setTurns([])}
              >
                {t('ai.new')}
              </Button>
              <Button type="submit" variant="primary" disabled={!question.trim() || !!waiting}>
                <Icon name="send" />
                {t('ai.send')}
              </Button>
            </div>
            <p className="text-xs text-ink-muted">{t('ai.notice')}</p>
          </form>
        )}
      </>
    );

  return (
    <Drawer open={open} onOpenChange={onOpenChange} title={t('ai.title')} side="end" header={header}>
      {body}
    </Drawer>
  );
}
