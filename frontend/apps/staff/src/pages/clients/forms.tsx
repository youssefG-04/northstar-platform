/**
 * Create and edit dialogs for clients and contacts. The server validates (one set of rules for the API, imports
 * and AI); the form shows its field errors, duplicates (L-1, with a link when the caller may open the record) and
 * stale versions (412 -> reload).
 */
import { $api, api } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import {
  Button,
  Dialog,
  FormErrorSummary,
  SelectField,
  TextAreaField,
  TextField,
  type SummaryItem,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState, type FormEvent, type ReactNode } from 'react';

import { CustomFieldInputs } from '../pipeline/shared';
import { CHANNELS, LIFECYCLES, serverErrors, type Company, type Contact, type ServerErrors } from './shared';

type Values = Record<string, string>;

function useFormState(initial: Values) {
  const [values, setValues] = useState(initial);
  const [errors, setErrors] = useState<ServerErrors>({ fields: {} });
  const [busy, setBusy] = useState(false);
  const field = (name: string) => ({
    name,
    value: values[name] ?? '',
    onChange: (event: { target: { value: string } }) => setValues((v) => ({ ...v, [name]: event.target.value })),
    error: errors.fields[name],
  });
  return { values, errors, setErrors, busy, setBusy, field };
}

function Problems({
  idPrefix,
  errors,
  labels,
  duplicateLink,
  onReload,
}: {
  idPrefix: string;
  errors: ServerErrors;
  labels: Record<string, string>;
  duplicateLink?: ReactNode;
  onReload: () => void;
}) {
  const { t } = useI18n();
  const items: SummaryItem[] = Object.entries(errors.fields).map(([name, message]) => ({
    fieldId: `${idPrefix}-${name}`,
    message: `${labels[name] ?? name}: ${message}`,
  }));
  return (
    <>
      <FormErrorSummary items={items} />
      {duplicateLink}
      {errors.stale ? (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-3 rounded-md border border-warning-border bg-warning-bg p-3 text-warning"
        >
          <span className="flex-1">{t('crm.conflict.stale')}</span>
          <Button compact onClick={onReload}>
            {t('crm.conflict.reload')}
          </Button>
        </div>
      ) : null}
      {errors.other ? (
        <p role="alert" className="rounded-md border border-danger-border bg-danger-bg p-3 text-danger">
          {errors.other}
        </p>
      ) : null}
    </>
  );
}

function MemberPicker({
  id,
  label,
  allowNone,
  ...props
}: {
  id: string;
  label: string;
  allowNone?: boolean;
  name: string;
  value: string;
  onChange: (event: { target: { value: string } }) => void;
  error: string | undefined;
}) {
  const { t } = useI18n();
  // People the viewer may assign records to (their teams and themselves; everyone for organization-wide roles).
  const people = $api.useQuery('get', '/api/v1/crm/assignees');
  const options = (people.data ?? []).map((m) => ({ value: m.id, label: m.email }));
  return (
    <SelectField
      id={id}
      label={label}
      options={allowNone ? [{ value: '', label: t('client.field.none') }, ...options] : options}
      {...props}
    />
  );
}

export function CompanyDialog({
  open,
  onOpenChange,
  company,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  company?: Company;
  onSaved?: (company: Company) => void;
}) {
  const { t } = useI18n();
  const { can } = useAuth();
  const queryClient = useQueryClient();
  const pickPeople = can('crm.reassign:manage'); // reassigning is its own permission (ADR-0029)
  const form = useFormState({
    name_en: company?.name.en ?? '',
    name_ar: company?.name.ar ?? '',
    lifecycle: company?.lifecycle ?? 'prospect',
    industry: company?.industry ?? '',
    website: company?.website ?? '',
    email: company?.email ?? '',
    phone: company?.phone ?? '',
    tax_id: company?.tax_id ?? '',
    notes: company?.notes ?? '',
    owner_id: company?.owner?.id ?? '',
    account_manager_id: company?.account_manager?.id ?? '',
  });
  const labels: Record<string, string> = {
    name_en: t('client.field.nameEn'),
    name_ar: t('client.field.nameAr'),
    lifecycle: t('client.field.lifecycle'),
    industry: t('client.field.industry'),
    website: t('client.field.website'),
    email: t('client.field.email'),
    phone: t('client.field.phone'),
    tax_id: t('client.field.taxId'),
    notes: t('client.field.notes'),
    owner_id: t('client.field.owner'),
    account_manager_id: t('client.field.accountManager'),
  };
  const id = (name: string) => `company-${name}`;
  const [custom, setCustom] = useState<Record<string, unknown>>(company?.custom ?? {});
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const v = form.values;
    const body = {
      name: { en: v.name_en ?? '', ar: v.name_ar ?? '' },
      lifecycle: v.lifecycle ?? 'prospect',
      industry: v.industry ?? '',
      website: v.website ?? '',
      email: v.email ?? '',
      phone: v.phone ?? '',
      tax_id: v.tax_id ?? '',
      notes: v.notes ?? '',
      ...(pickPeople && v.owner_id ? { owner_id: v.owner_id } : {}),
      ...(pickPeople ? { account_manager_id: v.account_manager_id || null } : {}),
      custom,
    };
    form.setBusy(true);
    form.setErrors({ fields: {} });
    try {
      const saved = company
        ? await api.PATCH('/api/v1/companies/{company_id}', {
            params: { path: { company_id: company.id }, header: { 'If-Match': `"${company.version}"` } },
            body,
          })
        : await api.POST('/api/v1/companies', { body });
      await queryClient.invalidateQueries();
      onOpenChange(false);
      if (saved.data) onSaved?.(saved.data);
    } catch (error) {
      form.setErrors(serverErrors(error, t, t('state.error.title')));
    } finally {
      form.setBusy(false);
    }
  };
  const duplicateLink = form.errors.duplicateOf ? (
    <p>
      <Link
        to="/clients/$companyId"
        params={{ companyId: form.errors.duplicateOf }}
        className="text-brand-text underline"
      >
        {t('crm.duplicate.open')}
      </Link>
    </p>
  ) : null;
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={t(company ? 'client.edit.title' : 'client.create.title')}>
      <form noValidate onSubmit={(e) => void submit(e)} className="flex flex-col gap-4">
        <Problems
          idPrefix="company"
          errors={form.errors}
          labels={labels}
          duplicateLink={duplicateLink}
          onReload={() => {
            void queryClient.invalidateQueries();
            onOpenChange(false);
          }}
        />
        <TextField
          id={id('name_en')}
          label={labels.name_en ?? ''}
          dir="ltr"
          hint={t('client.field.nameHint')}
          {...form.field('name_en')}
        />
        <TextField id={id('name_ar')} label={labels.name_ar ?? ''} dir="rtl" lang="ar" {...form.field('name_ar')} />
        <SelectField
          id={id('lifecycle')}
          label={labels.lifecycle ?? ''}
          options={LIFECYCLES.map((l) => ({ value: l, label: t(`clients.lifecycle.${l}`) }))}
          {...form.field('lifecycle')}
        />
        <TextField id={id('industry')} label={labels.industry ?? ''} {...form.field('industry')} />
        <TextField
          id={id('website')}
          label={labels.website ?? ''}
          dir="ltr"
          inputMode="url"
          {...form.field('website')}
        />
        <TextField id={id('email')} label={labels.email ?? ''} dir="ltr" type="email" {...form.field('email')} />
        <TextField id={id('phone')} label={labels.phone ?? ''} dir="ltr" type="tel" {...form.field('phone')} />
        <TextField id={id('tax_id')} label={labels.tax_id ?? ''} dir="ltr" {...form.field('tax_id')} />
        {pickPeople ? (
          <>
            <MemberPicker id={id('owner_id')} label={labels.owner_id ?? ''} {...form.field('owner_id')} />
            <MemberPicker
              id={id('account_manager_id')}
              label={labels.account_manager_id ?? ''}
              allowNone
              {...form.field('account_manager_id')}
            />
          </>
        ) : null}
        <CustomFieldInputs entity="companies" values={custom} onChange={setCustom} errors={form.errors.fields} />
        <TextAreaField id={id('notes')} label={labels.notes ?? ''} {...form.field('notes')} />
        <div className="flex justify-end gap-2">
          <Button onClick={() => onOpenChange(false)}>{t('common.cancel')}</Button>
          <Button type="submit" variant="primary" busy={form.busy}>
            {t(company ? 'client.save' : 'client.create.submit')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function ContactDialog({
  open,
  onOpenChange,
  companyId,
  contact,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  companyId: string;
  contact?: Contact;
}) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const form = useFormState({
    name: contact?.name ?? '',
    job_title: contact?.job_title ?? '',
    email: contact?.email ?? '',
    phone: contact?.phone ?? '',
    preferred_channel: contact?.preferred_channel ?? '',
    notes: contact?.notes ?? '',
  });
  const labels: Record<string, string> = {
    name: t('contact.field.name'),
    job_title: t('contact.field.jobTitle'),
    email: t('client.field.email'),
    phone: t('client.field.phone'),
    preferred_channel: t('contact.field.channel'),
    notes: t('client.field.notes'),
    company_id: t('contact.field.company'),
  };
  const id = (name: string) => `contact-${name}`;
  const [custom, setCustom] = useState<Record<string, unknown>>(contact?.custom ?? {});
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const v = form.values;
    const fields = {
      name: v.name ?? '',
      job_title: v.job_title ?? '',
      email: v.email ?? '',
      phone: v.phone ?? '',
      preferred_channel: v.preferred_channel ?? '',
      notes: v.notes ?? '',
      custom,
    };
    form.setBusy(true);
    form.setErrors({ fields: {} });
    try {
      if (contact) {
        await api.PATCH('/api/v1/contacts/{contact_id}', {
          params: { path: { contact_id: contact.id }, header: { 'If-Match': `"${contact.version}"` } },
          body: fields,
        });
      } else {
        await api.POST('/api/v1/contacts', { body: { company_id: companyId, ...fields } });
      }
      await queryClient.invalidateQueries();
      onOpenChange(false);
    } catch (error) {
      form.setErrors(serverErrors(error, t, t('state.error.title')));
    } finally {
      form.setBusy(false);
    }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={t(contact ? 'contact.edit.title' : 'contact.create.title')}>
      <form noValidate onSubmit={(e) => void submit(e)} className="flex flex-col gap-4">
        <Problems
          idPrefix="contact"
          errors={form.errors}
          labels={labels}
          onReload={() => {
            void queryClient.invalidateQueries();
            onOpenChange(false);
          }}
        />
        <TextField id={id('name')} label={labels.name ?? ''} required dir="auto" {...form.field('name')} />
        <TextField id={id('job_title')} label={labels.job_title ?? ''} dir="auto" {...form.field('job_title')} />
        <TextField id={id('email')} label={labels.email ?? ''} dir="ltr" type="email" {...form.field('email')} />
        <TextField id={id('phone')} label={labels.phone ?? ''} dir="ltr" type="tel" {...form.field('phone')} />
        <SelectField
          id={id('preferred_channel')}
          label={labels.preferred_channel ?? ''}
          options={[
            { value: '', label: t('contact.channel.none') },
            ...CHANNELS.map((c) => ({ value: c, label: t(`contact.channel.${c}`) })),
          ]}
          {...form.field('preferred_channel')}
        />
        <CustomFieldInputs entity="contacts" values={custom} onChange={setCustom} errors={form.errors.fields} />
        <TextAreaField id={id('notes')} label={labels.notes ?? ''} {...form.field('notes')} />
        <div className="flex justify-end gap-2">
          <Button onClick={() => onOpenChange(false)}>{t('common.cancel')}</Button>
          <Button type="submit" variant="primary" busy={form.busy}>
            {t(contact ? 'client.save' : 'contact.create.submit')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
