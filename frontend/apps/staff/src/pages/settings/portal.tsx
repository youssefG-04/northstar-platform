/**
 * The agency's look in its clients' portal (S1.9, FR-POR-01): a logo and one accent colour. The server adjusts the
 * accent until it reads well in each theme (DESIGN_SYSTEM §9); the preview shows the colour the portal will use.
 */
import { $api, api } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import { Button, ErrorState, LoadingState, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type CSSProperties, type FormEvent } from 'react';

import { FileField } from '../../app/FileField';
import { problemMessage } from '../../app/forms';
import { usePreferences } from '../../app/preferences';
import { fieldErrors } from '../commercial/shared';

type Brand = { logo_id: string | null; accent: string; accent_light: string; accent_dark: string };

function useDark(): boolean {
  const { theme } = usePreferences();
  if (theme !== 'system') return theme === 'dark';
  return typeof window !== 'undefined' && window.matchMedia('(prefers-color-scheme: dark)').matches;
}

/** The portal's primary button and a link, in this theme, with the accent the server made readable for it. */
function Preview({ brand }: { brand: Brand }) {
  const { t } = useI18n();
  const dark = useDark();
  const colour = dark ? brand.accent_dark : brand.accent_light;
  const style = colour
    ? ({
        '--ns-color-brand-primary': colour,
        '--ns-color-brand-hover': colour,
        '--ns-color-brand-pressed': colour,
        '--ns-color-brand-text': colour,
      } as CSSProperties)
    : undefined;
  return (
    <div style={style} className="flex flex-col gap-3 rounded-md border border-line bg-page p-4" aria-live="polite">
      <span className="text-sm text-ink-muted">{t('portalBrand.preview')}</span>
      <div className="flex flex-wrap items-center gap-4">
        <Button variant="primary" type="button" tabIndex={-1}>
          {t('portalBrand.sampleButton')}
        </Button>
        <span className="font-medium text-brand-text underline">{t('portalBrand.sampleLink')}</span>
      </div>
      {brand.accent && colour.toLowerCase() !== brand.accent.toLowerCase() ? (
        <p className="text-sm text-ink-secondary">{t('portalBrand.adjusted', { colour })}</p>
      ) : null}
    </div>
  );
}

function BrandForm({ brand }: { brand: Brand }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [form, setForm] = useState({ logo_id: brand.logo_id, accent: brand.accent });
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    setSaved(false);
    try {
      await api.PUT('/api/v1/portal-brand', { body: { logo_id: form.logo_id, accent: form.accent.trim() } });
      setErrors({});
      setSaved(true);
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/portal-brand'] });
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <form onSubmit={(e) => void save(e)} className="flex max-w-2xl flex-col gap-4" noValidate>
      <FileField
        id="portal-logo"
        label={t('portalBrand.logo')}
        context="portal.logo"
        accept="image/png,image/jpeg,image/webp"
        value={form.logo_id}
        error={errors.logo_id}
        onChange={(logo_id) => setForm({ ...form, logo_id })}
        onBusy={setBusy}
      />
      <p className="-mt-2 text-sm text-ink-muted">{t('portalBrand.logoHint')}</p>
      <TextField
        id="portal-accent"
        label={t('portalBrand.accent')}
        hint={t('portalBrand.accentHint')}
        dir="ltr"
        placeholder={t('portalBrand.accentPlaceholder')}
        value={form.accent}
        error={errors.accent}
        onChange={(e) => setForm({ ...form, accent: e.target.value })}
      />
      <Preview brand={brand} />
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      {saved ? (
        <p role="status" className="text-success">
          {t('portalBrand.saved')}
        </p>
      ) : null}
      <Button variant="primary" type="submit" disabled={busy} className="self-start">
        {t('common.save')}
      </Button>
    </form>
  );
}

export function PortalSettingsPage() {
  const { t } = useI18n();
  const brand = $api.useQuery('get', '/api/v1/portal-brand');
  return (
    <>
      <h1 className="mb-2 text-heading-lg font-semibold">{t('portalBrand.title')}</h1>
      <p className="mb-6 max-w-prose text-ink-secondary">{t('portalBrand.help')}</p>
      {brand.data ? (
        <BrandForm key={`${brand.data.logo_id ?? ''}${brand.data.accent}`} brand={brand.data} />
      ) : brand.isError ? (
        <ErrorState message={t('state.error.title')} onRetry={() => void brand.refetch()} />
      ) : (
        <LoadingState label={t('portalBrand.title')} />
      )}
    </>
  );
}
