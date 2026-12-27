'use client'

import { Loader2, RefreshCw } from 'lucide-react'
import { TakeawayList } from '@/components/takeaway-list'
import { Modal } from '@/components/ui/modal'
import { levelLabel } from '@/lib/levels'
import type { Level, SummaryPayload } from '@/lib/types'

interface SummaryDialogProps {
  open: boolean
  onClose: () => void
  level: Level
  summary: SummaryPayload | null
  loading: boolean
  error: string | null
  onGenerate: () => void
}

export function SummaryDialog({
  open,
  onClose,
  level,
  summary,
  loading,
  error,
  onGenerate,
}: SummaryDialogProps) {
  return (
    <Modal open={open} onClose={onClose} title="Exam summary">
      <p className="-mt-2 mb-5 text-sm text-ink-soft">
        Short takeaways from the whole PDF &middot; {levelLabel(level)}
      </p>

      {loading ? (
        <div role="status" aria-live="polite" className="space-y-3">
          <p className="flex items-center gap-2 text-ink-soft">
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            Writing your exam takeaways and checking each quote…
          </p>
          {[0, 1, 2].map((item) => (
            <div key={item} className="ink-loading rounded-lg bg-secondary/70 px-4 py-3">
              <div className="h-3.5 w-11/12 rounded-full bg-line/70" />
              <div className="mt-2 h-3.5 w-2/3 rounded-full bg-line/60" />
            </div>
          ))}
        </div>
      ) : null}

      {!loading && error && !summary ? (
        <div className="space-y-4">
          <p
            role="alert"
            className="rounded-lg border border-primary/50 bg-terracotta-soft px-4 py-3 text-sm text-foreground"
          >
            {error}
          </p>
          <button type="button" className="btn btn-primary" onClick={onGenerate}>
            <RefreshCw className="size-4" aria-hidden="true" />
            Try again
          </button>
        </div>
      ) : null}

      {!loading && summary ? (
        <div className="space-y-5">
          <TakeawayList takeaways={summary.takeaways} />
          <p className="border-t border-line/70 pt-4 text-sm text-ink-soft">
            Each point cites the page it came from. Open your PDF to check the exact wording.
          </p>
          {error ? (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          ) : null}
        </div>
      ) : null}
    </Modal>
  )
}
