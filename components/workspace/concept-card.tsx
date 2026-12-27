'use client'

import { useState } from 'react'
import { Trash2 } from 'lucide-react'
import { CitationBadge } from '@/components/citation-badge'
import type { Concept, Importance } from '@/lib/types'
import { cn } from '@/lib/utils'

const IMPORTANCE_STYLE: Record<Importance, { label: string; className: string }> = {
  core: { label: 'Core idea', className: 'border-primary/50 bg-terracotta-soft text-foreground' },
  supporting: { label: 'Supporting', className: 'border-sage/70 bg-sage-soft text-sage-ink' },
  detail: { label: 'Detail', className: 'border-line bg-secondary text-ink-soft' },
}

interface ConceptCardProps {
  concept: Concept
  index: number
  onDelete: (conceptId: string) => Promise<string | null>
}

export function ConceptCard({ concept, index, onDelete }: ConceptCardProps) {
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const importance = IMPORTANCE_STYLE[concept.importance] ?? IMPORTANCE_STYLE.supporting
  const showNote =
    Boolean(concept.citation_note) &&
    (concept.citation_status === 'flagged' || concept.citation_status === 'corrected_page')

  async function remove() {
    setBusy(true)
    setError(null)
    const message = await onDelete(concept.id)
    if (message) {
      setError(message)
      setBusy(false)
    }
  }

  return (
    <article className="flex h-full flex-col rounded-xl border border-line bg-card p-5 shadow-[0_1px_2px_rgba(59,47,47,0.05)]">
      <div className="flex-1">
      <header className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-baseline gap-2.5">
          <span aria-hidden="true" className="font-serif text-xl leading-none font-semibold text-primary">
            {String(index + 1).padStart(2, '0')}
          </span>
          <h3 className="font-serif text-xl leading-snug font-semibold text-balance text-foreground">
            {concept.title}
          </h3>
        </div>
        <span
          className={cn(
            'inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 text-sm leading-5 font-medium whitespace-nowrap',
            importance.className,
          )}
        >
          {importance.label}
        </span>
      </header>

      <dl className="mt-3.5 space-y-3">
        <div>
          <dt className="text-sm font-semibold tracking-wide text-ink-soft uppercase">
            Simple meaning
          </dt>
          <dd className="mt-0.5 leading-relaxed text-foreground">{concept.simple_meaning}</dd>
        </div>
        <div>
          <dt className="text-sm font-semibold tracking-wide text-ink-soft uppercase">
            Literal meaning
          </dt>
          <dd className="mt-0.5 leading-relaxed text-foreground">{concept.literal_meaning}</dd>
        </div>
      </dl>

      <figure className="mt-4 rounded-lg bg-background/70 px-4 py-3">
        <blockquote className="font-serif text-base leading-relaxed text-foreground italic">
          &ldquo;{concept.quote}&rdquo;
        </blockquote>
        <figcaption className="mt-2.5 flex flex-wrap items-center gap-2">
          <span className="chip">p. {concept.page_number}</span>
          <CitationBadge status={concept.citation_status} note={concept.citation_note} />
        </figcaption>
      </figure>

      {showNote && concept.citation_note ? (
        <p className="mt-2 text-sm text-ink-soft">{concept.citation_note}</p>
      ) : null}
      </div>

      <footer className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line/70 pt-3.5">
        <span className="text-sm text-ink-soft">
          {concept.source === 'user' ? 'Added by you' : 'Found in your PDF'}
        </span>
        {confirming ? (
          <div className="flex flex-wrap items-center justify-end gap-2">
            <span className="text-sm text-ink-soft">Remove it and its panel?</span>
            <button type="button" className="btn btn-danger btn-sm" onClick={remove} disabled={busy}>
              {busy ? 'Removing…' : 'Remove'}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setConfirming(false)}
              disabled={busy}
            >
              Keep
            </button>
          </div>
        ) : (
          <button
            type="button"
            className="btn btn-ghost btn-sm text-ink-soft hover:text-destructive"
            onClick={() => setConfirming(true)}
          >
            <Trash2 className="size-4" aria-hidden="true" />
            Remove
          </button>
        )}
      </footer>

      {error ? (
        <p
          role="alert"
          className="mt-2 rounded-lg border border-primary/50 bg-terracotta-soft px-3 py-2 text-sm text-foreground"
        >
          {error}
        </p>
      ) : null}
    </article>
  )
}
