'use client'

import { useId, useRef, useState, type DragEvent } from 'react'
import { useRouter } from 'next/navigation'
import { FileText, Loader2, Upload } from 'lucide-react'
import { api, errorMessage } from '@/lib/api'
import { cn } from '@/lib/utils'

const MAX_BYTES = 25 * 1024 * 1024

type Phase = 'idle' | 'uploading' | 'binding'

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

export function UploadForm() {
  const router = useRouter()
  const inputId = useId()
  const inputRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [phase, setPhase] = useState<Phase>('idle')
  const [error, setError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const busy = phase !== 'idle'

  function chooseFile(next: File | undefined) {
    setError(null)
    if (!next) return
    const looksLikePdf =
      next.type === 'application/pdf' || next.name.toLowerCase().endsWith('.pdf')
    if (!looksLikePdf) {
      setError("That doesn't look like a PDF. Pick a .pdf file.")
      return
    }
    if (next.size === 0) {
      setError('That file is empty. Pick another PDF.')
      return
    }
    if (next.size > MAX_BYTES) {
      setError('This PDF is larger than 25 MB. Try compressing it or splitting it.')
      return
    }
    setFile(next)
  }

  async function useSample() {
    setError(null)
    try {
      const res = await fetch('/sample.pdf')
      if (!res.ok) throw new Error('missing')
      chooseFile(new File([await res.blob()], 'machine-learning-basics.pdf', { type: 'application/pdf' }))
    } catch {
      setError("The sample PDF couldn't be loaded. Please upload your own.")
    }
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setDragging(false)
    if (busy) return
    chooseFile(event.dataTransfer.files?.[0])
  }

  async function start() {
    if (!file || busy) return
    setError(null)
    try {
      setPhase('uploading')
      const document = await api.uploadDocument(file)
      setPhase('binding')
      const comic = await api.createComic(document.document_id)
      router.push(`/c/${comic.id}`)
    } catch (cause) {
      setPhase('idle')
      setError(errorMessage(cause))
    }
  }

  const status =
    phase === 'uploading'
      ? 'Reading your PDF, page by page…'
      : phase === 'binding'
        ? 'Binding your comic…'
        : ''

  return (
    <section
      aria-labelledby={`${inputId}-title`}
      aria-busy={busy}
      onDragOver={(event) => {
        event.preventDefault()
        if (!busy) setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      className={cn(
        'rounded-xl border border-line bg-card p-1.5 shadow-[0_2px_4px_rgba(59,47,47,0.06),0_22px_44px_-30px_rgba(59,47,47,0.5)] transition-colors',
        dragging && 'border-primary',
      )}
    >
      <div
        className={cn(
          'rounded-lg border border-ink/75 p-5 transition-colors sm:p-6',
          dragging && 'bg-secondary/60',
        )}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="eyebrow">Start here</p>
            <h2
              id={`${inputId}-title`}
              className="mt-1 font-serif text-2xl leading-tight font-semibold text-balance"
            >
              Upload your study PDF
            </h2>
          </div>
          <span
            aria-hidden="true"
            className="mt-1 hidden h-10 w-3 shrink-0 rounded-b-sm bg-mustard sm:block"
          />
        </div>

        {!file ? (
          <label
            htmlFor={inputId}
            className="mt-5 flex cursor-pointer flex-col items-center gap-1.5 rounded-lg border border-dashed border-input bg-background/60 px-5 py-8 text-center transition-colors hover:bg-secondary/60 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring"
          >
            <span className="mb-1 inline-flex size-12 items-center justify-center rounded-full border border-ink/70 bg-card text-primary">
              <Upload className="size-5" aria-hidden="true" />
            </span>
            <span className="font-serif text-lg font-semibold text-foreground">
              Drop a PDF here, or choose one
            </span>
            <span className="text-sm text-ink-soft">
              PDF only &middot; up to 20 pages &middot; 25 MB max
            </span>
            <input
              ref={inputRef}
              id={inputId}
              type="file"
              accept="application/pdf,.pdf"
              className="sr-only"
              disabled={busy}
              onChange={(event) => {
                chooseFile(event.target.files?.[0])
                event.target.value = ''
              }}
            />
          </label>
        ) : (
          <div className="mt-5 rounded-lg border border-line bg-background/60 p-4">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 inline-flex size-10 shrink-0 items-center justify-center rounded-full border border-ink/60 bg-card text-primary">
                <FileText className="size-5" aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium text-foreground">{file.name}</p>
                <p className="text-sm text-ink-soft">{formatSize(file.size)} &middot; ready to illustrate</p>
              </div>
              {!busy ? (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm shrink-0"
                  onClick={() => {
                    setFile(null)
                    setError(null)
                    inputRef.current?.focus()
                  }}
                >
                  Change
                </button>
              ) : null}
            </div>

            <button type="button" className="btn btn-primary mt-4 w-full" onClick={start} disabled={busy}>
              {busy ? (
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              ) : (
                <Upload className="size-4" aria-hidden="true" />
              )}
              {busy ? status : 'Turn it into a comic'}
            </button>
          </div>
        )}

        {!file ? (
          <button type="button" className="btn btn-outline mt-3 w-full" onClick={useSample}>
            <FileText className="size-4" aria-hidden="true" />
            Try a sample PDF (Machine Learning)
          </button>
        ) : null}

        <p role="status" aria-live="polite" className={cn('text-sm text-ink-soft', busy ? 'mt-4' : 'sr-only')}>
          {status}
        </p>

        {error ? (
          <p
            role="alert"
            className="mt-3 rounded-lg border border-primary/50 bg-terracotta-soft px-4 py-2.5 text-sm text-foreground"
          >
            {error}
          </p>
        ) : null}
      </div>
    </section>
  )
}
