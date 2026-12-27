'use client'

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import useSWR from 'swr'
import {
  ArrowLeft,
  BookOpenCheck,
  Loader2,
  Plus,
  RefreshCw,
  Share2,
} from 'lucide-react'
import { ApiError, api, errorMessage, fetchWorkspace, workspaceKey } from '@/lib/api'
import { levelLabel, pageWord } from '@/lib/levels'
import type { ConceptCreateInput, Level, SummaryPayload, Workspace as WorkspaceData } from '@/lib/types'
import { ConceptCard } from './concept-card'
import { ConceptForm } from './concept-form'
import { LevelPicker } from './level-picker'
import { PanelsSection } from './panels-section'
import { ShareDialog } from './share-dialog'
import { SummaryDialog } from './summary-dialog'

interface WorkspaceProps {
  comicId: string
  initialLevel: Level
}

interface ConceptRun {
  level: Level
  status: 'loading' | 'error'
  message?: string
}

export function Workspace({ comicId, initialLevel }: WorkspaceProps) {
  const [level, setLevel] = useState<Level>(initialLevel)
  const { data, error, isLoading, mutate } = useSWR<WorkspaceData>(
    workspaceKey(comicId, level),
    fetchWorkspace,
  )

  const requestedLevels = useRef(new Set<Level>())
  const [conceptRun, setConceptRun] = useState<ConceptRun | null>(null)
  const [conceptRetry, setConceptRetry] = useState(0)

  const [adding, setAdding] = useState(false)
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState<string | null>(null)
  const [summaryOpen, setSummaryOpen] = useState(false)
  const [summaryBusy, setSummaryBusy] = useState(false)
  const [summaryError, setSummaryError] = useState<string | null>(null)
  const [freshSummary, setFreshSummary] = useState<SummaryPayload | null>(null)
  const [shareOpen, setShareOpen] = useState(false)

  // First visit to a level: extract its ideas straight away.
  useEffect(() => {
    if (!data || data.concepts.length > 0) return
    if (requestedLevels.current.has(level)) return
    requestedLevels.current.add(level)
    setConceptRun({ level, status: 'loading' })
    api
      .generateConcepts(comicId, level)
      .then(() => {
        setConceptRun((run) => (run && run.level === level ? null : run))
        void mutate()
      })
      .catch((cause) => {
        setConceptRun({ level, status: 'error', message: errorMessage(cause) })
      })
  }, [data, level, comicId, mutate, conceptRetry])

  const concepts = data?.concepts ?? []
  const panels = data?.panels ?? []
  const progress = data?.progress ?? { generated: 0, total: 0 }
  const summary = freshSummary ?? data?.summary ?? null
  const generating = conceptRun?.level === level && conceptRun.status === 'loading'
  const generateError =
    conceptRun?.level === level && conceptRun.status === 'error'
      ? (conceptRun.message ?? 'We could not pull the ideas out of this PDF.')
      : null
  const pickerLocked = generating || panelBusy || summaryBusy

  function retryConcepts() {
    requestedLevels.current.delete(level)
    setConceptRun(null)
    setConceptRetry((tick) => tick + 1)
  }

  function changeLevel(next: Level) {
    if (next === level || pickerLocked) return
    setLevel(next)
    setAdding(false)
    setPanelError(null)
    setSummaryOpen(false)
    setShareOpen(false)
    setSummaryError(null)
    setFreshSummary(null)
    const url = new URL(window.location.href)
    url.searchParams.set('level', next)
    window.history.replaceState(null, '', `${url.pathname}${url.search}`)
  }

  async function addConcept(input: ConceptCreateInput) {
    await api.addConcept(comicId, level, input)
    setAdding(false)
    setPanelError(null)
    await mutate()
  }

  async function deleteConcept(conceptId: string): Promise<string | null> {
    try {
      await api.deleteConcept(conceptId)
      await mutate()
      return null
    } catch (cause) {
      return errorMessage(cause)
    }
  }

  async function drawPanels() {
    if (panelBusy) return
    setPanelBusy(true)
    setPanelError(null)
    try {
      await api.generateNextPanels(comicId, level)
      await mutate()
    } catch (cause) {
      setPanelError(errorMessage(cause))
      if (cause instanceof ApiError && cause.status === 409) void mutate()
    } finally {
      setPanelBusy(false)
    }
  }

  async function generateSummary() {
    if (summaryBusy) return
    setSummaryBusy(true)
    setSummaryError(null)
    try {
      const result = await api.generateSummary(comicId, level)
      setFreshSummary({ takeaways: result.takeaways, created_at: result.created_at })
      await mutate()
    } catch (cause) {
      setSummaryError(errorMessage(cause))
    } finally {
      setSummaryBusy(false)
    }
  }

  function openSummary() {
    setSummaryError(null)
    setSummaryOpen(true)
    if (!summary && !summaryBusy) void generateSummary()
  }

  const share = data?.share ?? { exists: false, url: null, created_at: null }

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-b border-line/80">
        <div className="mx-auto flex w-full max-w-5xl items-center justify-between gap-4 px-5 py-3.5 sm:px-8">
          <Link href="/" className="btn btn-ghost btn-sm -ml-2">
            <ArrowLeft className="size-4" aria-hidden="true" />
            New comic
          </Link>
          <Link
            href="/"
            className="rounded-sm font-serif text-xl font-bold tracking-tight text-foreground transition-colors hover:text-primary"
          >
            Comic Study
          </Link>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-5 pt-7 pb-16 sm:px-8 sm:pt-10">
        {isLoading ? (
          <WorkspaceSkeleton />
        ) : error && !data ? (
          <WorkspaceError
            notFound={error instanceof ApiError && error.status === 404}
            message={
              error instanceof ApiError && error.status === 404
                ? "We couldn't find that comic. The link may be mistyped, or the comic was never saved."
                : errorMessage(error)
            }
            onRetry={() => void mutate()}
          />
        ) : data ? (
          <>
            <div className="flex flex-col gap-6 border-b border-line/80 pb-7 md:flex-row md:items-end md:justify-between">
              <div className="min-w-0">
                <p className="eyebrow">Your comic</p>
                <h1 className="mt-1.5 font-serif text-3xl leading-tight font-semibold text-balance sm:text-4xl">
                  {data.comic.title}
                </h1>
                <p className="mt-2 text-sm text-ink-soft">
                  {pageWord(data.comic.page_count)} PDF &middot; {levelLabel(level)}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  className="btn btn-outline"
                  onClick={openSummary}
                  disabled={generating || concepts.length === 0 || summaryBusy}
                >
                  {summaryBusy ? (
                    <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <BookOpenCheck className="size-4" aria-hidden="true" />
                  )}
                  {summary || summaryBusy ? 'Exam summary' : 'Make exam summary'}
                </button>
                <button
                  type="button"
                  className="btn btn-outline"
                  onClick={() => setShareOpen(true)}
                >
                  <Share2 className="size-4" aria-hidden="true" />
                  Share
                </button>
              </div>
            </div>

            <section
              aria-label="Reading level"
              className="mt-7 rounded-xl border border-line bg-card/70 p-5"
            >
              <LevelPicker value={level} onChange={changeLevel} disabled={pickerLocked} />
            </section>

            <section aria-labelledby="ideas-heading" className="mt-11">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <h2
                    id="ideas-heading"
                    className="font-serif text-2xl font-semibold text-balance sm:text-3xl"
                  >
                    The ideas
                  </h2>
                  <p className="mt-1 max-w-2xl text-ink-soft">
                    Taken from your PDF for this level. Remove one you don&apos;t need, or add
                    your own.
                  </p>
                </div>
                {concepts.length > 0 ? (
                  <span className="chip">
                    {concepts.length} idea{concepts.length === 1 ? '' : 's'}
                  </span>
                ) : null}
              </div>

              <div className="mt-5">
                {generating ? (
                  <ConceptSkeleton />
                ) : generateError ? (
                  <div className="rounded-xl border border-primary/50 bg-terracotta-soft px-5 py-5">
                    <p role="alert" className="text-foreground">
                      {generateError}
                    </p>
                    <button type="button" className="btn btn-outline btn-sm mt-3" onClick={retryConcepts}>
                      <RefreshCw className="size-4" aria-hidden="true" />
                      Try again
                    </button>
                  </div>
                ) : concepts.length > 0 ? (
                  <div className="grid items-stretch gap-4 md:grid-cols-2">
                    {concepts.map((concept, index) => (
                      <ConceptCard
                        key={concept.id}
                        concept={concept}
                        index={index}
                        onDelete={deleteConcept}
                      />
                    ))}
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-line bg-card/60 px-6 py-8 text-center">
                    <p className="text-ink-soft">
                      No ideas for this level yet. Add one of your own, or ask for them again.
                    </p>
                    <button
                      type="button"
                      className="btn btn-outline btn-sm mt-3"
                      onClick={retryConcepts}
                    >
                      <RefreshCw className="size-4" aria-hidden="true" />
                      Extract ideas
                    </button>
                  </div>
                )}
              </div>

              {!generating && !generateError ? (
                <div className="mt-4">
                  {adding ? (
                    <ConceptForm
                      pageCount={data.comic.page_count}
                      onSubmit={addConcept}
                      onCancel={() => setAdding(false)}
                    />
                  ) : (
                    <button
                      type="button"
                      onClick={() => setAdding(true)}
                      className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-ink/45 bg-card/60 px-5 py-4 text-ink-soft transition-colors hover:bg-secondary/60 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background focus-visible:outline-none"
                    >
                      <Plus className="size-4" aria-hidden="true" />
                      Add a concept of your own
                    </button>
                  )}
                </div>
              ) : null}
            </section>

            <section aria-labelledby="comic-heading" className="mt-12">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <h2
                    id="comic-heading"
                    className="font-serif text-2xl font-semibold text-balance sm:text-3xl"
                  >
                    The comic
                  </h2>
                  <p className="mt-1 max-w-2xl text-ink-soft">
                    Drawn a few panels at a time from the ideas above. Each panel cites the page
                    its idea came from.
                  </p>
                </div>
                {progress.total > 0 && !generating ? (
                  <span className="chip">
                    {progress.generated} of {progress.total} drawn
                  </span>
                ) : null}
              </div>

              <div className="mt-6">
                {generating ? (
                  <div className="rounded-xl border border-dashed border-line bg-card/60 px-6 py-8 text-center text-ink-soft">
                    Panels will appear here once the ideas are ready.
                  </div>
                ) : (
                  <PanelsSection
                    panels={panels}
                    concepts={concepts}
                    progress={progress}
                    busy={panelBusy}
                    error={panelError}
                    onDrawNext={drawPanels}
                  />
                )}
              </div>
            </section>

            <p className="mt-12 rounded-lg bg-secondary/60 px-4 py-3 text-sm text-ink-soft">
              There are no accounts here: bookmark this page&apos;s address to come back, and keep
              it to yourself &mdash; anyone with the address can edit this comic. Use Share for a
              read-only link.
            </p>

            <SummaryDialog
              open={summaryOpen}
              onClose={() => setSummaryOpen(false)}
              level={level}
              summary={summary}
              loading={summaryBusy}
              error={summaryError}
              onGenerate={() => void generateSummary()}
            />
            <ShareDialog
              open={shareOpen}
              onClose={() => setShareOpen(false)}
              comicId={comicId}
              level={level}
              share={share}
              onMutate={async () => {
                await mutate()
              }}
            />
          </>
        ) : null}
      </main>

      <footer className="border-t border-line/80">
        <div className="mx-auto w-full max-w-5xl px-5 py-6 text-sm text-ink-soft sm:px-8">
          Character art: Open Peeps by Pablo Stanley (CC0, openpeeps.com).
        </div>
      </footer>
    </div>
  )
}

function WorkspaceSkeleton() {
  return (
    <div role="status" aria-live="polite">
      <p className="flex items-center gap-2 text-ink-soft">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        Opening your comic…
      </p>
      <div aria-hidden="true" className="ink-loading mt-5">
        <div className="border-b border-line/80 pb-7">
          <div className="h-4 w-24 rounded-full bg-line/70" />
          <div className="mt-4 h-10 w-2/3 max-w-md rounded-lg bg-line/70" />
          <div className="mt-4 h-4 w-44 rounded-full bg-line/60" />
        </div>
        <div className="mt-7 h-40 rounded-xl border border-line/70 bg-card/80" />
        <div className="mt-10 grid gap-4 md:grid-cols-2">
          {[0, 1].map((item) => (
            <div key={item} className="h-64 rounded-xl border border-line/70 bg-card/80" />
          ))}
        </div>
      </div>
    </div>
  )
}

function ConceptSkeleton() {
  return (
    <div role="status" aria-live="polite">
      <p className="flex items-center gap-2 text-ink-soft">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        Reading your PDF and picking the main ideas for this level…
      </p>
      <div aria-hidden="true" className="ink-loading mt-4 grid gap-4 md:grid-cols-2">
        {[0, 1].map((item) => (
          <div key={item} className="rounded-xl border border-line bg-card p-5">
            <div className="h-6 w-3/5 rounded-md bg-line/70" />
            <div className="mt-4 h-4 w-full rounded-full bg-line/60" />
            <div className="mt-2 h-4 w-11/12 rounded-full bg-line/50" />
            <div className="mt-4 h-4 w-4/5 rounded-full bg-line/60" />
            <div className="mt-2 h-4 w-2/3 rounded-full bg-line/50" />
            <div className="mt-5 h-16 rounded-lg bg-secondary/80" />
          </div>
        ))}
      </div>
    </div>
  )
}

function WorkspaceError({
  notFound,
  message,
  onRetry,
}: {
  notFound: boolean
  message: string
  onRetry: () => void
}) {
  return (
    <div className="mx-auto mt-8 max-w-xl rounded-xl border border-line bg-card p-1.5">
      <div className="rounded-lg border border-ink/70 px-6 py-10 text-center">
        <p className="eyebrow">{notFound ? 'Not found' : 'Something went wrong'}</p>
        <h1 className="mt-2 font-serif text-3xl font-semibold text-balance">
          {notFound ? 'That comic is not on the shelf.' : 'We could not open this comic.'}
        </h1>
        <p className="mt-3 text-ink-soft">{message}</p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          {!notFound ? (
            <button type="button" className="btn btn-primary" onClick={onRetry}>
              <RefreshCw className="size-4" aria-hidden="true" />
              Try again
            </button>
          ) : null}
          <Link href="/" className="btn btn-outline">
            Start a new comic
          </Link>
        </div>
      </div>
    </div>
  )
}
