import { CitationBadge } from '@/components/citation-badge'
import type { Takeaway } from '@/lib/types'

export function TakeawayList({ takeaways }: { takeaways: Takeaway[] }) {
  return (
    <ol className="space-y-5">
      {takeaways.map((takeaway, index) => (
        <li key={`${index}-${takeaway.text.slice(0, 24)}`} className="flex gap-3.5">
          <span
            aria-hidden="true"
            className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full border border-ink/40 bg-mustard-soft font-serif text-base font-semibold text-foreground"
          >
            {index + 1}
          </span>
          <div className="min-w-0 flex-1">
            <p className="leading-relaxed text-foreground">{takeaway.text}</p>
            <div className="mt-2 flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
              <span className="chip">p. {takeaway.page_number}</span>
              <CitationBadge status={takeaway.citation_status} note={takeaway.citation_note} />
            </div>
            {takeaway.quote ? (
              <blockquote className="mt-2 font-serif text-base leading-relaxed text-ink-soft italic">
                &ldquo;{takeaway.quote}&rdquo;
              </blockquote>
            ) : null}
            {takeaway.citation_status === 'unverified' && takeaway.citation_note ? (
              <p className="mt-1 text-sm text-ink-soft">{takeaway.citation_note}</p>
            ) : null}
          </div>
        </li>
      ))}
    </ol>
  )
}
