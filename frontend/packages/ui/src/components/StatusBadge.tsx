import { cn } from '../cn';
import { Icon, type IconName } from './icons';

export type Tone = 'success' | 'warning' | 'danger' | 'info' | 'neutral';

const TONES: Record<Tone, { className: string; icon: IconName }> = {
  success: { className: 'bg-success-bg text-success', icon: 'checkCircle' },
  warning: { className: 'bg-warning-bg text-warning', icon: 'alert' },
  danger: { className: 'bg-danger-bg text-danger', icon: 'xOctagon' },
  info: { className: 'bg-info-bg text-info', icon: 'info' },
  neutral: { className: 'bg-subtle text-ink-secondary', icon: 'circleDashed' },
};

/** A status is never colour alone: icon + text label (DESIGN_SYSTEM §2.3, WCAG 1.4.1). */
export function StatusBadge({ tone, label }: { tone: Tone; label: string }) {
  return (
    <span
      className={cn('inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-sm font-medium', TONES[tone].className)}
    >
      <Icon name={TONES[tone].icon} size={14} />
      {label}
    </span>
  );
}
