import { cn } from '../cn';
import { Icon, type IconName } from './icons';

export type Tone = 'success' | 'warning' | 'danger' | 'info' | 'neutral';

const TONES: Record<Tone, { className: string; icon: IconName }> = {
  success: { className: 'border-success-border bg-success-bg text-success', icon: 'checkCircle' },
  warning: { className: 'border-warning-border bg-warning-bg text-warning', icon: 'alert' },
  danger: { className: 'border-danger-border bg-danger-bg text-danger', icon: 'xOctagon' },
  info: { className: 'border-info-border bg-info-bg text-info', icon: 'info' },
  neutral: { className: 'border-line bg-subtle text-ink-secondary', icon: 'circleDashed' },
};

/** A status is never colour alone: icon + text label (DESIGN_SYSTEM §2.3, WCAG 1.4.1). */
export function StatusBadge({ tone, label }: { tone: Tone; label: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 text-sm font-medium',
        TONES[tone].className,
      )}
    >
      <Icon name={TONES[tone].icon} size={14} />
      {label}
    </span>
  );
}
