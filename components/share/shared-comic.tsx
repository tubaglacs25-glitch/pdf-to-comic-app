import Link from 'next/link'
import { ComicPanel } from '@/components/comic-panel'
import { ListenButton } from '@/components/listen-button'
import { SiteHeader } from '@/components/site-header'
import { TakeawayList } from '@/components/takeaway-list'
import { levelLabel, pageWord } from '@/lib/levels'
import type { ShareView } from '@/lib/types'

export function SharedComic({ share }: { share: ShareView }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <SiteHeader />

      <main className="mx-auto w-full max-w-4xl flex-1 px-5 pb-16 sm:px-8">
        <header className="border-b border-line/80 pb-6">
          <p className="eyebrow">Shared comic</p>
          <h1 className="mt-1.5 font-serif text-3xl leading-tight font-semibold text-balance sm:text-4xl">
            {share.title}
          </h1>
          <p className="mt-2 text-sm text-ink-soft">
            {pageWord(share.page_count)} PDF &middot; {levelLabel(share.level)} &middot; read-only
          </p>
        </header>

        <section aria-label="Comic panels" className="mt-9 space-y-10">
          {share.panels.length > 0 ? (
            <ListenButton panels={share.panels} label="Play the whole story" />
          ) : null}
          {share.panels.length > 0 ? (
            share.panels.map((panel, index) => (
              <ComicPanel
                key={`${panel.position}-${index}`}
                panel={panel}
                index={index}
                delayMs={Math.min(index, 2) * 90}
                className="mx-auto w-full max-w-3xl"
              />
            ))
          ) : (
            <p className="rounded-xl border border-dashed border-line bg-card/60 px-6 py-10 text-center text-ink-soft">
              No panels have been drawn for this level yet. Check back soon.
            </p>
          )}
        </section>

        {share.summary && share.summary.takeaways.length > 0 ? (
          <section
            aria-labelledby="shared-summary"
            className="mx-auto mt-14 w-full max-w-3xl rounded-xl border border-line bg-card p-1.5"
          >
            <div className="rounded-lg border border-ink/70 px-5 py-6 sm:px-7">
              <p className="eyebrow">Exam summary</p>
              <h2 id="shared-summary" className="mt-1.5 font-serif text-2xl font-semibold">
                {levelLabel(share.level)}
              </h2>
              <div className="mt-5">
                <TakeawayList takeaways={share.summary.takeaways} />
              </div>
            </div>
          </section>
        ) : null}

        <div className="mx-auto mt-12 flex max-w-3xl flex-col items-center gap-2 rounded-xl bg-secondary/60 px-6 py-7 text-center">
          <p className="font-serif text-xl font-semibold">Want one for your own notes?</p>
          <p className="text-sm text-ink-soft">
            Upload a study PDF and get an illustrated comic like this one.
          </p>
          <Link href="/" className="btn btn-primary mt-2">
            Make your own comic
          </Link>
        </div>
      </main>

      <footer className="border-t border-line/80">
        <div className="mx-auto w-full max-w-6xl px-5 py-6 text-sm text-ink-soft sm:px-8">
          Shared as a read-only link: it shows only the comic and its summary, never the original
          PDF. Character art: Open Peeps by Pablo Stanley (CC0, openpeeps.com).
        </div>
      </footer>
    </div>
  )
}
