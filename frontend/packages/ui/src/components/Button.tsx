import { Slot } from '@radix-ui/react-slot';
import { forwardRef, type ButtonHTMLAttributes } from 'react';

import { cn } from '../cn';

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';

// Every state has its own token in both themes (DESIGN_SYSTEM §2): rest, hover, pressed, disabled.
const VARIANTS: Record<Variant, string> = {
  primary: 'bg-brand text-on-brand hover:bg-brand-hover active:bg-brand-pressed',
  secondary: 'bg-surface text-ink border border-input hover:bg-hover active:bg-subtle',
  ghost: 'bg-transparent text-ink hover:bg-hover active:bg-subtle',
  danger: 'bg-danger-solid text-on-danger hover:bg-danger-solid-hover',
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  compact?: boolean;
  busy?: boolean;
  asChild?: boolean;
}

/** Targets are at least 32px high (WCAG 2.5.8 asks for 24px). `busy` keeps the label and announces progress. */
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'secondary', compact = false, busy = false, asChild = false, className, disabled, children, ...rest },
  ref,
) {
  const Component = asChild ? Slot : 'button';
  return (
    <Component
      ref={ref}
      type={asChild ? undefined : (rest.type ?? 'button')}
      aria-busy={busy || undefined}
      disabled={asChild ? undefined : disabled || busy}
      className={cn(
        'inline-flex items-center justify-center gap-2 rounded-md px-4 font-medium transition-colors duration-150',
        'disabled:cursor-not-allowed disabled:border-line disabled:bg-disabled disabled:text-ink-disabled',
        compact ? 'h-8 text-sm' : 'h-9 text-md',
        VARIANTS[variant],
        className,
      )}
      {...rest}
    >
      {children}
    </Component>
  );
});
