/**
 * Icon registry (DESIGN_SYSTEM §7). Every icon declares whether it mirrors in RTL; lucide-react may only be imported
 * here (lint-enforced), so no icon can be used without that decision.
 */
import {
  AlertTriangle,
  Archive,
  ArrowLeft,
  ArrowRight,
  Building2,
  ChartColumn,
  CalendarClock,
  CalendarDays,
  CalendarRange,
  Briefcase,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleDashed,
  Clock,
  Copy,
  Download,
  FileSignature,
  FileText,
  GitMerge,
  Globe,
  GripVertical,
  Home,
  Info,
  Lock,
  LogOut,
  Menu,
  Monitor,
  Pencil,
  Moon,
  Network,
  Play,
  Plus,
  ReceiptText,
  RefreshCw,
  Search,
  SendHorizontal,
  Settings,
  Square,
  SquareKanban,
  ShieldCheck,
  Sparkles,
  Sun,
  Target,
  Trash2,
  Upload,
  Users,
  X,
  XOctagon,
  Zap,
  type LucideIcon,
} from 'lucide-react';

import { cn } from '../cn';

interface IconDefinition {
  component: LucideIcon;
  mirror: boolean;
}

export const icons = {
  alert: { component: AlertTriangle, mirror: false },
  archive: { component: Archive, mirror: false },
  back: { component: ArrowLeft, mirror: true },
  briefcase: { component: Briefcase, mirror: false },
  calendar: { component: CalendarDays, mirror: false },
  calendarClock: { component: CalendarClock, mirror: false },
  calendarRange: { component: CalendarRange, mirror: false },
  chart: { component: ChartColumn, mirror: false },
  building: { component: Building2, mirror: false },
  check: { component: Check, mirror: false },
  checkCircle: { component: CheckCircle2, mirror: false },
  chevronDown: { component: ChevronDown, mirror: false },
  chevronNext: { component: ChevronRight, mirror: true },
  chevronPrevious: { component: ChevronLeft, mirror: true },
  forward: { component: ArrowRight, mirror: true },
  circleDashed: { component: CircleDashed, mirror: false },
  clock: { component: Clock, mirror: false },
  close: { component: X, mirror: false },
  copy: { component: Copy, mirror: false },
  fileSignature: { component: FileSignature, mirror: false },
  fileText: { component: FileText, mirror: false },
  download: { component: Download, mirror: false },
  edit: { component: Pencil, mirror: false },
  globe: { component: Globe, mirror: false },
  kanban: { component: SquareKanban, mirror: true },
  merge: { component: GitMerge, mirror: true },
  grip: { component: GripVertical, mirror: false },
  home: { component: Home, mirror: false },
  info: { component: Info, mirror: false },
  lock: { component: Lock, mirror: false },
  menu: { component: Menu, mirror: false },
  moon: { component: Moon, mirror: false },
  network: { component: Network, mirror: false },
  monitor: { component: Monitor, mirror: false },
  play: { component: Play, mirror: true },
  plus: { component: Plus, mirror: false },
  receipt: { component: ReceiptText, mirror: true },
  refresh: { component: RefreshCw, mirror: false },
  search: { component: Search, mirror: false },
  send: { component: SendHorizontal, mirror: true },
  settings: { component: Settings, mirror: false },
  shield: { component: ShieldCheck, mirror: false },
  signOut: { component: LogOut, mirror: true },
  sparkles: { component: Sparkles, mirror: false },
  stop: { component: Square, mirror: false },
  sun: { component: Sun, mirror: false },
  target: { component: Target, mirror: false },
  trash: { component: Trash2, mirror: false },
  zap: { component: Zap, mirror: false },
  upload: { component: Upload, mirror: false },
  users: { component: Users, mirror: false },
  xOctagon: { component: XOctagon, mirror: false },
} satisfies Record<string, IconDefinition>;

export type IconName = keyof typeof icons;

/** Decorative unless `label` is given (then it is announced). Icons always sit next to a visible label or a name. */
export function Icon({
  name,
  label,
  size = 16,
  className,
}: {
  name: IconName;
  label?: string;
  size?: number;
  className?: string;
}) {
  const { component: Component, mirror } = icons[name];
  return (
    <Component
      width={size}
      height={size}
      strokeWidth={1.5}
      aria-hidden={label ? undefined : true}
      aria-label={label}
      role={label ? 'img' : undefined}
      className={cn('shrink-0', mirror && 'ns-mirror', className)}
    />
  );
}
