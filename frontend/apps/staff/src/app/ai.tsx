/**
 * The AI panel (S-14; S1.11 part 1, FR-AI-01): an end-side drawer on every page. Answers separate facts,
 * calculations, predictions and recommendations; each statement links to the records it rests on (source chips).
 * Statements whose numbers could not be traced to a source are left out by the server and counted here. When AI is
 * off, at its monthly limit or unreachable, the panel says so; it never shows a made-up answer.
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

const USE = 'ai.assistant:use';

interface Panel {
  available: boolean;
  open: (question?: string) => void;
}

const PanelContext = createContext<Panel>({ available: false, open: () => undefined });

export const useAiPanel = (): Panel => useContext(PanelContext);

/** Holds the panel's open state for the whole shell, so any page (the home's "Ask AI") can open it. */
export function AiPanelProvider({ children }: { children: ReactNode }) {
  const { can } = useAuth();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState('');
  const available = can(USE);
  const value = useMemo<Panel>(
    () => ({
      available,
      open: (question) => {
        setDraft(question ?? '');
        setOpen(true);
      },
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
};

const OUTCOME: Record<Turn['outcome'], MessageKey | null> = {
  answered: null,
  refused: 'ai.outcome.refused',
  limit: 'ai.outcome.limit',
  too_long: 'ai.outcome.too_long',
  unavailable: 'ai.outcome.unavailable',
  unanswered: 'ai.outcome.unanswered',
};

function SourceChips({ ids, sources }: { ids: string[]; sources: Source[] }) {
  const { t } = useI18n();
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

function Conversation({ turns, waiting }: { turns: Turn[]; waiting: string | null }) {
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

function AiPanel({ open, onOpenChange, draft }: { open: boolean; onOpenChange: (o: boolean) => void; draft: string }) {
  const { t, date, locale } = useI18n();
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
      if (data) setTurns((prev) => [...prev, data]);
    } catch (error) {
      setQuestion(text);
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setWaiting(null);
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/ai/status'] });
    }
  };

  const s = status.data;
  const header = s ? (
    <p className="-mt-2 text-sm text-ink-secondary">
      {t(s.provider === 'claude' ? 'ai.provider.claude' : 'ai.provider.local', { model: s.model })}
      {can('org.settings:manage') && s.state !== 'off' ? ` · ${t('ai.used', { used: s.used, cap: s.cap })}` : ''}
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
            <Conversation turns={turns} waiting={waiting} />
          ) : (
            <p className="text-ink-secondary">{t('ai.intro')}</p>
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
