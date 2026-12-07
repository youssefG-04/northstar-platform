/** Upload one file straight to storage and keep its id (ADR-0009). The security scan runs on the server afterwards. */
import { uploadFile } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import { Icon } from '@northstar/ui';
import { useState } from 'react';

import { fieldErrors } from '../pages/commercial/shared';
import { problemMessage } from './forms';

export function FileField({
  id,
  label,
  context,
  accept,
  value,
  error,
  onChange,
  onBusy,
}: {
  id: string;
  label: string;
  context: string;
  accept: string;
  value: string | null;
  error?: string | undefined;
  onChange: (id: string | null) => void;
  onBusy?: (busy: boolean) => void;
}) {
  const { t } = useI18n();
  const [name, setName] = useState('');
  const [state, setState] = useState<'uploading' | 'done' | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const pick = async (file: File | undefined) => {
    if (!file) return;
    setFailure(null);
    setName(file.name);
    setState('uploading');
    onBusy?.(true);
    try {
      onChange(await uploadFile(file, context));
      setState('done');
    } catch (problem) {
      setState(null);
      const fields = fieldErrors(problem, t);
      setFailure(fields.name ?? fields.size ?? problemMessage(problem, t('file.failed')));
    } finally {
      onBusy?.(false);
    }
  };
  const message = failure ?? error;
  return (
    <div className="flex flex-col gap-1">
      <span className="text-sm font-medium">{label}</span>
      <div className="flex flex-wrap items-center gap-2">
        <input
          id={id}
          type="file"
          accept={accept}
          className="peer sr-only"
          aria-invalid={message ? true : undefined}
          aria-describedby={`${id}-state`}
          disabled={state === 'uploading'}
          onChange={(e) => {
            void pick(e.target.files?.[0]);
            e.target.value = ''; // the same file can be chosen again
          }}
        />
        <label
          htmlFor={id}
          className="inline-flex h-9 cursor-pointer items-center gap-2 rounded-md border border-input bg-surface px-4 font-medium peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-focus hover:bg-hover"
        >
          <Icon name="upload" />
          {t(value ? 'file.replace' : 'file.choose')}
          <span className="sr-only">: {label}</span>
        </label>
        {value ? (
          <button
            type="button"
            className="inline-flex size-8 items-center justify-center rounded-md hover:bg-hover"
            aria-label={t('file.remove')}
            title={t('file.remove')}
            onClick={() => {
              setState(null);
              onChange(null);
            }}
          >
            <Icon name="close" size={16} />
          </button>
        ) : null}
      </div>
      <p id={`${id}-state`} role="status" className="text-sm text-ink-muted">
        {state === 'uploading' ? t('file.uploading', { name }) : null}
        {state === 'done' && value ? t('file.uploaded', { name }) : null}
        {state === null && value ? t('file.attached') : null}
      </p>
      {message ? (
        <p role="alert" className="text-sm text-danger">
          {message}
        </p>
      ) : null}
    </div>
  );
}
