'use client'

import { useEffect, useRef, useState } from 'react'
import { Check, Copy, Link2, Loader2, Unlink } from 'lucide-react'
import { Modal } from '@/components/ui/modal'
import { api, errorMessage } from '@/lib/api'
import { levelLabel } from '@/lib/levels'
import type { Level, ShareInfo } from '@/lib/types'

interface ShareDialogProps {
  open: boolean
  onClose: () => void
  comicId: string
  level: Level
  share: ShareInfo
  onMutate: () => Promise<void>
}

function tokenFromUrl(url: string | null): string | null {
  if (!url) return null
  const match = url.match(/\/s\/([^/?#]+)/)
  return match ? match[1] : null
}

export function ShareDialog({
  open,
  onClose,
  comicId,
  level,
  share,
  onMutate,
}: ShareDialogProps) {
  const [origin, setOrigin] = useState('')
  const [busyAction, setBusyAction] = useState<'create' | 'delete' | 'sync' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState<'idle' | 'done' | 'failed'>('idle')
  const [confirmingDelete, setConfirmingDelete] = useState(false)
  const [knownLevel, setKnownLevel] = useState<Level | null>(null)
  const copyTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const token = tokenFromUrl(share.url)
  const link = origin && token ? `${origin}/s/${token}` : ''

  useEffect(() => {
    if (open) setOrigin(window.location.origin)
  }, [open])

  useEffect(() => {
    if (!open) {
      setConfirmingDelete(false)
      setError(null)
      setCopied('idle')
      setKnownLevel(null)
    }
  }, [open])

  useEffect(() => {
    return () => {
      if (copyTimer.current) clearTimeout(copyTimer.current)
    }
  }, [])

  async function run(action: 'create' | 'delete' | 'sync') {
    if (busyAction) return
    setBusyAction(action)
    setError(null)
    setCopied('idle')
    try {
      if (action === 'delete') {
        await api.deleteShare(comicId)
        setKnownLevel(null)
      } else {
        const result = await api.createShare(comicId, level)
        setKnownLevel(result.level)
      }
      setConfirmingDelete(false)
      await onMutate()
    } catch (cause) {
      setError(errorMessage(cause))
    } finally {
      setBusyAction(null)
    }
  }

  async function copyLink() {
    if (!link) return
    try {
      await navigator.clipboard.writeText(link)
      setCopied('done')
    } catch {
      setCopied('failed')
    }
    if (copyTimer.current) clearTimeout(copyTimer.current)
    copyTimer.current = setTimeout(() => setCopied('idle'), 2500)
  }

  const shownLevel = knownLevel
  const needsLevelSync = token !== null && shownLevel !== level

  return (
    <Modal open={open} onClose={onClose} title="Share this comic">
      <p className="-mt-2 mb-5 text-ink-soft">
        A read-only link for friends. They see your comic panels and exam summary &mdash; never
        your PDF, its page text, or this editor.
      </p>

      {!token ? (
        <div className="space-y-4">
          <button
            type="button"
            className="btn btn-primary w-full sm:w-auto"
            onClick={() => run('create')}
            disabled={busyAction !== null}
          >
            {busyAction === 'create' ? (
              <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            ) : (
              <Link2 className="size-4" aria-hidden="true" />
            )}
            {busyAction === 'create' ? 'Creating link…' : 'Create share link'}
          </button>
          <p className="text-sm text-ink-soft">
            The link works for the current level: {levelLabel(level)}. You can turn it off at any
            time.
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          <div>
            <label htmlFor="share-link" className="field-label">
              Share link
            </label>
            <div className="flex flex-col gap-2 sm:flex-row">
              <input
                id="share-link"
                className="field min-w-0 flex-1 font-mono text-sm"
                readOnly
                value={link || 'Preparing link…'}
                onFocus={(event) => event.currentTarget.select()}
              />
              <button
                type="button"
                className="btn btn-primary shrink-0"
                onClick={copyLink}
                disabled={!link}
              >
                {copied === 'done' ? (
                  <Check className="size-4" aria-hidden="true" />
                ) : (
                  <Copy className="size-4" aria-hidden="true" />
                )}
                {copied === 'done' ? 'Copied' : 'Copy link'}
              </button>
            </div>
            <p role="status" aria-live="polite" className="mt-1.5 text-sm text-ink-soft">
              {copied === 'failed'
                ? 'Copying was blocked by the browser. Select the link and copy it by hand.'
                : shownLevel
                  ? `Shows the comic and summary for: ${levelLabel(shownLevel)}.`
                  : 'Shows the comic and summary only.'}
            </p>
          </div>

          {needsLevelSync ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-secondary/70 px-4 py-3">
              <p className="text-sm text-ink-soft">
                You are reading at{' '}
                <span className="font-medium text-foreground">{levelLabel(level)}</span>. Make the
                link open this level instead?
              </p>
              <button
                type="button"
                className="btn btn-outline btn-sm"
                onClick={() => run('sync')}
                disabled={busyAction !== null}
              >
                {busyAction === 'sync' ? (
                  <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                ) : null}
                Use this level
              </button>
            </div>
          ) : null}

          <div className="border-t border-line/70 pt-4">
            {confirmingDelete ? (
              <div className="flex flex-wrap items-center gap-2">
                <p className="mr-auto text-sm text-ink-soft">
                  Friends will lose access right away. The link stops working for good.
                </p>
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  onClick={() => run('delete')}
                  disabled={busyAction !== null}
                >
                  {busyAction === 'delete' ? (
                    <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <Unlink className="size-4" aria-hidden="true" />
                  )}
                  Turn off link
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setConfirmingDelete(false)}
                  disabled={busyAction !== null}
                >
                  Keep link
                </button>
              </div>
            ) : (
              <button
                type="button"
                className="btn btn-ghost btn-sm text-ink-soft hover:text-destructive"
                onClick={() => setConfirmingDelete(true)}
              >
                <Unlink className="size-4" aria-hidden="true" />
                Turn off link
              </button>
            )}
          </div>
        </div>
      )}

      {error ? (
        <p
          role="alert"
          className="mt-4 rounded-lg border border-primary/50 bg-terracotta-soft px-4 py-2.5 text-sm text-foreground"
        >
          {error}
        </p>
      ) : null}
    </Modal>
  )
}
