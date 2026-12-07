/** Credit notes (N-9): take back an issued invoice, or part of it, and optionally bill its work again. */
import { api } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import { Button, Dialog, SelectField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors, lockHeader } from '../commercial/shared';
import { toMinor } from '../pipeline/shared';
import { today } from '../time/task';
import type { Invoice } from './shared';

export function CreditDialog({ invoice, onClose }: { invoice: Invoice; onClose: () => void }) {
  const { t, locale, money } = useI18n();
  const queryClient = useQueryClient();
  const { currency } = invoice;
  const untouched = invoice.owed_minor === invoice.total_minor; // only then can all of it be taken back
  const [scope, setScope] = useState<'all' | 'part'>(untouched ? 'all' : 'part');
  const [again, setAgain] = useState(false);
  const [reason, setReason] = useState('');
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const lines = invoice.lines
    .map((l) => ({ line_id: l.id, amount_minor: toMinor(amounts[l.id] ?? '', currency) ?? -1 }))
    .filter((l) => l.amount_minor !== 0);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    const missing = reason.trim() ? {} : { reason: t('crm.error.required') };
    setErrors(missing);
    if (!reason.trim() || (scope === 'part' && lines.some((l) => l.amount_minor < 0))) return;
    setBusy(true);
    try {
      await api.POST('/api/v1/invoices/{invoice_id}/credit-notes', {
        params: { path: { invoice_id: invoice.id }, header: lockHeader(invoice.version) },
        body: { reason, today: today(), bill_again: scope === 'all' && again, ...(scope === 'part' ? { lines } : {}) },
      });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      const found = fieldErrors(error, t);
      setErrors(found);
      setFailure(found.lines ?? problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t('billing.credit.new')}
      description={t('billing.credit.help', { amount: money(invoice.owed_minor, currency) })}
    >
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        {untouched ? (
          <SelectField
            id="credit-scope"
            label={t('billing.credit.scope')}
            value={scope}
            options={[
              { value: 'all', label: t('billing.credit.all') },
              { value: 'part', label: t('billing.credit.part') },
            ]}
            onChange={(e) => setScope(e.target.value === 'all' ? 'all' : 'part')}
          />
        ) : null}
        {scope === 'all' ? (
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={again} onChange={(e) => setAgain(e.target.checked)} />
            <span>{t('billing.credit.again')}</span>
          </label>
        ) : (
          <fieldset className="flex flex-col gap-3">
            <legend className="mb-2 font-semibold">{t('billing.credit.amounts')}</legend>
            {invoice.lines.map((l) => {
              const at = lines.findIndex((x) => x.line_id === l.id);
              const invalid = toMinor(amounts[l.id] ?? '', currency) === null;
              return (
                <TextField
                  key={l.id}
                  id={`credit-${l.id}`}
                  label={locale === 'ar' ? l.description_ar || l.description_en : l.description_en || l.description_ar}
                  hint={t('billing.credit.of', { amount: money(l.total_minor, currency) })}
                  inputMode="decimal"
                  value={amounts[l.id] ?? ''}
                  error={invalid ? t('crm.error.invalid') : errors[`lines[${at}].amount_minor`]}
                  onChange={(e) => setAmounts({ ...amounts, [l.id]: e.target.value })}
                />
              );
            })}
          </fieldset>
        )}
        <TextField
          id="credit-reason"
          label={t('billing.reason')}
          hint={t('billing.credit.reasonHint')}
          required
          value={reason}
          error={errors.reason}
          onChange={(e) => setReason(e.target.value)}
        />
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" variant="primary" disabled={busy}>
            {t('billing.credit.issue')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
