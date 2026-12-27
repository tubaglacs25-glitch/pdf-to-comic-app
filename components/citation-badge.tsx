import { Check, CircleDashed, Flag, type LucideIcon } from 'lucide-react'
import type { CitationStatus, SummaryCitationStatus } from '@/lib/types'
import { cn } from '@/lib/utils'

type Status = CitationStatus | SummaryCitationStatus

const BADGES: Record<Status, { label: string; tone: string; iconColor: string; Icon: LucideIcon }> = {
  verified: {
    label: 'Quote verified',
    tone: 'border-sage/70 bg-sage-soft text-sage-ink',
    iconColor: 'text-sage-ink',
    Icon: Check,
  },
  corrected_page: {
    label: 'Page corrected',
    tone: 'border-sage/70 bg-sage-soft text-sage-ink',
    iconColor: 'text-sage-ink',
    Icon: Check,
  },
  flagged: {
    label: 'Quote needs a look',
    tone: 'border-primary/60 bg-terracotta-soft text-foreground',
    iconColor: 'text-primary',
    Icon: Flag,
  },
  unverified: {
    label: 'Quote not checked',
    tone: 'border-line bg-secondary text-ink-soft',
    iconColor: 'text-ink-soft',
    Icon: CircleDashed,
  },
}

export function CitationBadge({
  status,
  note,
  className,
}: {
  status: Status
  note?: string | null
  className?: string
}) {
  const badge = BADGES[status] ?? BADGES.unverified
  const Icon = badge.Icon
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-sm leading-5 font-medium whitespace-nowrap',
        badge.tone,
        className,
      )}
      title={note || undefined}
    >
      <Icon className={cn('size-4 shrink-0', badge.iconColor)} aria-hidden="true" />
      {badge.label}
    </span>
  )
}
