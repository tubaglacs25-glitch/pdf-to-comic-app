'use client'

import { useId, useState } from 'react'
import { ChevronDown, Lightbulb } from 'lucide-react'
import type { Panel, SharedPanel } from '@/lib/types'
import { cn } from '@/lib/utils'
import { CitationBadge } from './citation-badge'
import { PanelArt } from './panel-art'
import { ListenButton } from './listen-button'

interface ComicPanelProps {
  panel: Panel | SharedPanel
  index: number
  title?: string
  delayMs?: number
  className?: string
}

export function ComicPanel({ panel, index, title, delayMs = 0, className }: ComicPanelProps) {
  const [open, setOpen] = useState(false)
  const noteId = useId()
  const showNote =
    Boolean(panel.citation_note) &&
    (panel.citation_status === 'flagged' || panel.citation_status === 'corrected_page')

  return (
    <figure
      className={cn('page-turn', className)}
      style={delayMs ? { animationDelay: `${delayMs}ms` } : undefined}
    >
      <div className="mb-3 flex items-baseline justify-between gap-3 px-0.5">
        <h3 className="font-serif text-lg leading-snug font-semibold text-foreground">
          <span className="text-ink-soft">Panel {index + 1}</span>
          {title ? <span> · {title}</span> : null}
        </h3>
        <span className="shrink-0 text-sm text-ink-soft">
          {panel.kind === 'diagram' ? 'Diagram' : 'Scene'}
        </span>
      </div>

      <div className="panel-frame">
        <div className="panel-frame-inner">
          <PanelArt
            assets={panel.assets}
            dialogue={panel.dialogue}
            caption={panel.caption}
            diagram={panel.diagram}
          />
        </div>
      </div>

      <figcaption className="mt-4 space-y-3">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <button
            type="button"
            onClick={() => setOpen((value) => !value)}
            aria-expanded={open}
            aria-controls={noteId}
            className="btn btn-outline btn-sm rounded-full"
          >
            <Lightbulb className="size-4 text-primary" aria-hidden="true" />
            What it really means
            <ChevronDown
              className={cn('size-4 transition-transform duration-200', open && 'rotate-180')}
              aria-hidden="true"
            />
          </button>
          <ListenButton panels={[panel]} label="Listen" />
          <span className="chip">p. {panel.page_number}</span>
          <CitationBadge status={panel.citation_status} note={panel.citation_note} />
        </div>

        {open ? (
          <div
            id={noteId}
            className="note-reveal rounded-lg border border-line bg-card px-4 py-3 text-foreground"
          >
            {panel.what_it_really_means}
          </div>
        ) : null}

        {showNote && panel.citation_note ? (
          <p className="text-sm text-ink-soft">{panel.citation_note}</p>
        ) : null}

        <details className="text-sm text-ink-soft">
          <summary className="w-fit cursor-pointer font-medium text-primary underline-offset-4 select-none hover:underline">
            Quote from page {panel.page_number}
          </summary>
          <blockquote className="mt-2 rounded-lg bg-secondary/60 px-4 py-3 font-serif text-base text-foreground italic">
            &ldquo;{panel.quote}&rdquo;
          </blockquote>
        </details>
      </figcaption>
    </figure>
  )
}
