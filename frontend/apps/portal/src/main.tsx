import './styles.css';

import { AuthProvider } from '@northstar/auth';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { RouterProvider } from '@tanstack/react-router';
import { StrictMode, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';

import { PortalI18n } from './i18n';
import { PreferencesProvider, usePreferences } from './preferences';
import { router } from './router';

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, refetchOnWindowFocus: false } },
});

function Localized({ children }: { children: ReactNode }) {
  const { locale } = usePreferences();
  return <PortalI18n locale={locale}>{children}</PortalI18n>;
}

const element = document.getElementById('root');
if (!element) throw new Error('Missing #root element');
createRoot(element).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <PreferencesProvider>
        <Localized>
          <AuthProvider>
            <RouterProvider router={router} />
          </AuthProvider>
        </Localized>
      </PreferencesProvider>
    </QueryClientProvider>
  </StrictMode>,
);
