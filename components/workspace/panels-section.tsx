'use client'

import { useMemo } from 'react'
import { Check, Loader2, PenLine } from 'lucide-react'
import { ComicPanel } from '@/components/comic-panel'
import { ListenButton } from '@/components/listen-button'
import type { Concept, Panel, Progress } from '@/lib/types'

const CHUNK_SIZE = 3

interface PanelsSectionProps {
  panels: Panel[]
  concepts: Concept[]
  progress: Progress
  busy: boolean
  error: string | null
  onDrawNext: () => void
}

export function PanelsSection({
  panels,
  concepts,
  progress,
  busy,
  error,
  onDrawNext,
}: PanelsSectionProps) {
  const titles = useMemo(
    () => new Map(concepts.map((concept) => [concept.id, concept.title])),
    [concepts],
  )
  const remaining = Math.max(0, progress.total - progress.generated)
  const nextChunk = Math.min(CHUNK_SIZE, remaining)

  if (progress.total === 0) {
    return (
      <div className="rounded-xl border border-dashed border-line bg-card/60 px-6 py-10 text-center">
        <p className="text-ink-soft">Add an idea above and its panel will be drawn here.</p>
      </div>
    )
  }

  return (
    <div className="space-y-8">
      {panels.length > 0 ? (
        <div className="space-y-10">
          <div className="flex justify-center">
            <ListenButton key={panels.length} panels={panels} label="Play the whole story" />
          </div>
          {panels.map((panel, index) => (
            <ComicPanel
              key={panel.id}
              panel={panel}
              index={index}
              title={titles.get(panel.concept_id)}
              delayMs={Math.min(index, 2) * 90}
              className="mx-auto w-full max-w-3xl"
            />
          ))}
        </div>
      ) : null}

      {error ? (
        <p
          role="alert"
          className="rounded-lg border border-primary/50 bg-terracotta-soft px-4 py-3 text-sm text-foreground"
        >
          {error}
        </p>
      ) : null}

      {remaining > 0 ? (
        <div className="mx-auto flex max-w-3xl flex-col items-center gap-3 rounded-xl border border-dashed border-ink/45 bg-card/70 px-6 py-8 text-center">
          <p className="font-serif text-xl font-semibold text-balance">
            {panels.length === 0
              ? 'Your ideas are ready to be drawn.'
              : `${remaining} idea${remaining === 1 ? '' : 's'} still waiting for a panel.`}
          </p>
          <p className="max-w-md text-sm text-ink-soft">
            Panels are drawn {CHUNK_SIZE} at a time so each one stays quick and never repeats the
            background or layout of the panel before it.
          </p>
          <button type="button" className="btn btn-primary mt-1" onClick={onDrawNext} disabled={busy}>
            {busy ? (
              <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            ) : (
              <PenLine className="size-4" aria-hidden="true" />
            )}
            {busy
              ? 'Inking the next panels…'
              : panels.length === 0
                ? `Draw the first ${nextChunk} panel${nextChunk === 1 ? '' : 's'}`
                : `Draw the next ${nextChunk} panel${nextChunk === 1 ? '' : 's'}`}
          </button>
          <p role="status" aria-live="polite" className="text-sm text-ink-soft">
            {busy ? 'This takes a few seconds while the artist works.' : ''}
          </p>
        </div>
      ) : (
        <p className="mx-auto flex max-w-3xl items-center justify-center gap-2 rounded-xl bg-sage-soft px-5 py-3 text-center text-sm font-medium text-sage-ink">
          <Check className="size-4 shrink-0" aria-hidden="true" />
          Every idea for this level has a panel.
        </p>
      )}
    </div>
  )
}
