import type { Metadata } from 'next'
import Link from 'next/link'
import { SiteHeader } from '@/components/site-header'
import { SharedComic } from '@/components/share/shared-comic'
import type { ShareView } from '@/lib/types'

export const metadata: Metadata = {
  title: 'Shared comic',
}

export const dynamic = 'force-dynamic'

const BACKEND_URL = (process.env.BACKEND_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')

type Loaded = { state: 'ok'; share: ShareView } | { state: 'missing' } | { state: 'error' }

async function loadShare(token: string): Promise<Loaded> {
  try {
    const response = await fetch(`${BACKEND_URL}/api/share/${encodeURIComponent(token)}`, {
      cache: 'no-store',
    })
    if (response.status === 404) return { state: 'missing' }
    if (!response.ok) return { state: 'error' }
    return { state: 'ok', share: (await response.json()) as ShareView }
  } catch {
    return { state: 'error' }
  }
}

function ShareMessage({
  eyebrow,
  title,
  body,
  children,
}: {
  eyebrow: string
  title: string
  body: string
  children: React.ReactNode
}) {
  return (
    <div className="flex min-h-dvh flex-col">
      <SiteHeader />
      <main className="mx-auto flex w-full max-w-2xl flex-1 items-start justify-center px-5 pt-10 sm:px-8">
        <div className="w-full rounded-xl border border-line bg-card p-1.5">
          <div className="rounded-lg border border-ink/70 px-6 py-10 text-center">
            <p className="eyebrow">{eyebrow}</p>
            <h1 className="mt-2 font-serif text-3xl font-semibold text-balance">{title}</h1>
            <p className="mt-3 text-ink-soft">{body}</p>
            <div className="mt-6 flex flex-wrap justify-center gap-3">{children}</div>
          </div>
        </div>
      </main>
    </div>
  )
}

export default async function SharePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params
  const result = await loadShare(token)

  if (result.state === 'ok') {
    return <SharedComic share={result.share} />
  }

  if (result.state === 'missing') {
    return (
      <ShareMessage
        eyebrow="Link unshared"
        title="This share link is gone."
        body="It doesn't exist or the owner turned it off. Ask them for a fresh link, or make a comic of your own."
      >
        <Link href="/" className="btn btn-primary">
          Make your own comic
        </Link>
      </ShareMessage>
    )
  }

  return (
    <ShareMessage
      eyebrow="Temporarily unavailable"
      title="We couldn't open this comic right now."
      body="The comic server didn't answer. Give it a moment, then try again."
    >
      <Link href={`/s/${encodeURIComponent(token)}`} className="btn btn-primary">
        Try again
      </Link>
      <Link href="/" className="btn btn-outline">
        Go to Comic Study
      </Link>
    </ShareMessage>
  )
}
