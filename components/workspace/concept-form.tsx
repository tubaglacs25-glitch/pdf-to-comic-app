'use client'

import { useId, useState, type FormEvent } from 'react'
import { Loader2, Plus } from 'lucide-react'
import { errorMessage } from '@/lib/api'
import type { ConceptCreateInput, Importance } from '@/lib/types'

interface ConceptFormProps {
  pageCount: number
  onSubmit: (input: ConceptCreateInput) => Promise<void>
  onCancel: () => void
}

export function ConceptForm({ pageCount, onSubmit, onCancel }: ConceptFormProps) {
  const id = useId()
  const [title, setTitle] = useState('')
  const [pageNumber, setPageNumber] = useState('')
  const [quote, setQuote] = useState('')
  const [simpleMeaning, setSimpleMeaning] = useState('')
  const [literalMeaning, setLiteralMeaning] = useState('')
  const [importance, setImportance] = useState<Importance>('supporting')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function validate(): string | ConceptCreateInput {
    const trimmedTitle = title.trim()
    const page = Number(pageNumber)
    const trimmedQuote = quote.trim()
    const trimmedSimple = simpleMeaning.trim()
    const trimmedLiteral = literalMeaning.trim()

    if (!trimmedTitle) return 'Give the idea a short title.'
    if (trimmedTitle.length > 80) return 'Keep the title under 80 characters.'
    if (!Number.isInteger(page) || page < 1 || page > pageCount) {
      return `Pick a page between 1 and ${pageCount}.`
    }
    if (!trimmedSimple) return 'Write the simple meaning in a sentence or two.'
    if (trimmedSimple.length > 240) return 'Keep the simple meaning under 240 characters.'
    if (!trimmedLiteral) return 'Write the literal meaning in a sentence or two.'
    if (trimmedLiteral.length > 280) return 'Keep the literal meaning under 280 characters.'
    if (!trimmedQuote) return 'Add the exact quote from that page.'
    if (trimmedQuote.length > 400 || trimmedQuote.split(/\s+/).length > 30) {
      return 'Keep the quote under 30 words and 400 characters, so it can be checked against the page.'
    }
    return {
      title: trimmedTitle,
      page_number: page,
      quote: trimmedQuote,
      simple_meaning: trimmedSimple,
      literal_meaning: trimmedLiteral,
      importance,
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const result = validate()
    if (typeof result === 'string') {
      setError(result)
      return
    }
    setError(null)
    setBusy(true)
    try {
      await onSubmit(result)
    } catch (cause) {
      setError(errorMessage(cause))
      setBusy(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="rounded-xl border border-ink/70 bg-card p-1.5">
      <div className="space-y-4 rounded-lg border border-line p-5">
        <div>
          <h3 className="font-serif text-xl font-semibold">Add your own concept</h3>
          <p className="mt-1 text-sm text-ink-soft">
            It joins the end of the list and gets a panel when the comic reaches it. The quote is
            checked against the page you cite.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-[1fr_10rem]">
          <div>
            <label htmlFor={`${id}-title`} className="field-label">
              Title
            </label>
            <input
              id={`${id}-title`}
              className="field"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={80}
              placeholder="e.g. Light-dependent reactions"
              required
            />
          </div>
          <div>
            <label htmlFor={`${id}-page`} className="field-label">
              Page number
            </label>
            <input
              id={`${id}-page`}
              className="field"
              type="number"
              inputMode="numeric"
              min={1}
              max={pageCount}
              value={pageNumber}
              onChange={(event) => setPageNumber(event.target.value)}
              placeholder={`1 to ${pageCount}`}
              required
            />
          </div>
        </div>

        <div>
          <label htmlFor={`${id}-quote`} className="field-label">
            Exact quote from that page
          </label>
          <textarea
            id={`${id}-quote`}
            className="field"
            value={quote}
            onChange={(event) => setQuote(event.target.value)}
            rows={3}
            placeholder="Copy the sentence from your PDF, word for word."
            required
          />
          <p className="field-hint mt-1">Up to 30 words. We check it really appears on that page.</p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor={`${id}-simple`} className="field-label">
              Simple meaning
            </label>
            <textarea
              id={`${id}-simple`}
              className="field"
              value={simpleMeaning}
              onChange={(event) => setSimpleMeaning(event.target.value)}
              rows={3}
              maxLength={240}
              placeholder="Explain it the way you would to a friend."
              required
            />
          </div>
          <div>
            <label htmlFor={`${id}-literal`} className="field-label">
              Literal meaning
            </label>
            <textarea
              id={`${id}-literal`}
              className="field"
              value={literalMeaning}
              onChange={(event) => setLiteralMeaning(event.target.value)}
              rows={3}
              maxLength={280}
              placeholder="What the textbook literally says it means."
              required
            />
          </div>
        </div>

        <div>
          <label htmlFor={`${id}-importance`} className="field-label">
            Importance
          </label>
          <select
            id={`${id}-importance`}
            className="field sm:max-w-xs"
            value={importance}
            onChange={(event) => setImportance(event.target.value as Importance)}
          >
            <option value="core">Core idea &mdash; must know</option>
            <option value="supporting">Supporting &mdash; good to know</option>
            <option value="detail">Detail &mdash; nice to know</option>
          </select>
        </div>

        {error ? (
          <p
            role="alert"
            className="rounded-lg border border-primary/50 bg-terracotta-soft px-4 py-2.5 text-sm text-foreground"
          >
            {error}
          </p>
        ) : null}

        <div className="flex flex-wrap items-center gap-2">
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? (
              <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            ) : (
              <Plus className="size-4" aria-hidden="true" />
            )}
            {busy ? 'Adding…' : 'Add concept'}
          </button>
          <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
        </div>
      </div>
    </form>
  )
}
