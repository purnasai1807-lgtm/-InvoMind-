import type { ReactNode } from 'react';

type BadgeTone = 'neutral' | 'info' | 'success' | 'warning' | 'danger';

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: 'bg-slate-100 text-slate-700 ring-slate-200',
  info: 'bg-blue-50 text-blue-700 ring-blue-200',
  success: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  warning: 'bg-amber-50 text-amber-800 ring-amber-200',
  danger: 'bg-rose-50 text-rose-700 ring-rose-200',
};

export function statusTone(status: string): BadgeTone {
  const s = status.toLowerCase();
  if (['approved', 'erp_synced', 'passed', 'synced', 'completed', 'ok', 'no_duplicate', 'low'].includes(s)) {
    return 'success';
  }
  if (['failed', 'validation_failed', 'rejected', 'confirmed_duplicate', 'critical', 'high', 'error'].includes(s)) {
    return 'danger';
  }
  if (
    [
      'pending',
      'pending_review',
      'in_review',
      'changes_requested',
      'corrections_requested',
      'passed_with_warnings',
      'possible_duplicate',
      'manual_investigation',
      'duplicate_flagged',
      'medium',
      'degraded',
    ].includes(s)
  ) {
    return 'warning';
  }
  if (['queued', 'ocr_processing', 'running', 'extracted', 'validated'].includes(s)) {
    return 'info';
  }
  return 'neutral';
}

export function Badge({
  children,
  tone,
  className = '',
}: {
  children: ReactNode;
  tone?: BadgeTone;
  className?: string;
}) {
  const resolved = tone ?? (typeof children === 'string' ? statusTone(children) : 'neutral');
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${TONE_CLASSES[resolved]} ${className}`}
    >
      {children}
    </span>
  );
}
