/**
 * Step-up re-authentication prompt (N-23; FRONTEND_ARCHITECTURE §5). Privileged actions run through
 * `useStepUp()(action)`: if the server answers auth.step_up_required, the user confirms their password and the
 * action is retried once. The password goes only to allauth's re-authentication endpoint.
 */
import { withStepUp } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, Dialog, TextField } from '@northstar/ui';
import { createContext, useCallback, useContext, useRef, useState, type FormEvent, type ReactNode } from 'react';

type Runner = <T>(action: () => Promise<T>) => Promise<T>;
const StepUpContext = createContext<Runner | null>(null);

export function StepUpProvider({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState('');
  const resolver = useRef<((value: string | null) => void) | null>(null);

  const ask = useCallback(
    () =>
      new Promise<string | null>((resolve) => {
        resolver.current = resolve;
        setPassword('');
        setOpen(true);
      }),
    [],
  );
  const finish = (value: string | null) => {
    resolver.current?.(value);
    resolver.current = null;
    setOpen(false);
  };
  const run = useCallback<Runner>((action) => withStepUp(action, ask), [ask]);

  return (
    <StepUpContext.Provider value={run}>
      {children}
      <Dialog
        open={open}
        onOpenChange={(next) => (next ? undefined : finish(null))}
        title={t('auth.stepUp.title')}
        description={t('auth.stepUp.body')}
      >
        <form
          className="flex flex-col gap-4"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            finish(password);
          }}
        >
          <TextField
            id="step-up-password"
            label={t('auth.password')}
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <div className="flex justify-end gap-2">
            <Button onClick={() => finish(null)}>{t('common.cancel')}</Button>
            <Button type="submit" variant="primary">
              {t('auth.stepUp.submit')}
            </Button>
          </div>
        </form>
      </Dialog>
    </StepUpContext.Provider>
  );
}

export function useStepUp(): Runner {
  const run = useContext(StepUpContext);
  if (!run) throw new Error('useStepUp must be used inside <StepUpProvider>');
  return run;
}
