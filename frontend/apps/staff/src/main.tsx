import './styles.css';
import './app/csp';

import { AuthProvider } from '@northstar/auth';
import { I18nProvider } from '@northstar/i18n';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { RouterProvider } from '@tanstack/react-router';
import { StrictMode, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';

import { PreferencesProvider, usePreferences } from './app/preferences';
import { StepUpProvider } from './app/step-up';
import { router } from './router';

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, refetchOnWindowFocus: false } },
});

function Localized({ children }: { children: ReactNode }) {
  const { locale } = usePreferences();
  return <I18nProvider locale={locale}>{children}</I18nProvider>;
}

export function Root() {
  return (
    <QueryClientProvider client={queryClient}>
      <PreferencesProvider>
        <Localized>
          <AuthProvider>
            <StepUpProvider>
              <RouterProvider router={router} />
            </StepUpProvider>
          </AuthProvider>
        </Localized>
      </PreferencesProvider>
    </QueryClientProvider>
  );
}

const element = document.getElementById('root');
if (!element) throw new Error('Missing #root element');
createRoot(element).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
