import { BookOpenText, MessageSquareQuote, Share2 } from 'lucide-react'
import { PanelArt } from '@/components/panel-art'
import { SiteHeader } from '@/components/site-header'
import { UploadForm } from '@/components/upload-form'
import { SAMPLE_PANEL } from '@/lib/sample-panel'

const STEPS = [
  {
    icon: BookOpenText,
    title: 'Upload a PDF',
    body: 'Up to 20 pages of selectable text. The main ideas are pulled out page by page, with the exact quote that supports each one.',
  },
  {
    icon: MessageSquareQuote,
    title: 'Pick your reading level',
    body: "Explain like I'm 2, I know a little bit, or I'm revising. Switch any time — every level gets its own ideas, panels and summary.",
  },
  {
    icon: Share2,
    title: 'Read, check and share',
    body: 'Panels are drawn three at a time. Every quote is checked against its page, and a read-only link shows friends the comic — never your PDF.',
  },
]

export default function HomePage() {
  return (
    <div className="flex min-h-dvh flex-col">
      <SiteHeader />

      <main className="mx-auto w-full max-w-6xl flex-1 px-5 pb-16 sm:px-8">
        <div className="grid items-start gap-10 pt-4 sm:pt-8 lg:grid-cols-[1.05fr_0.95fr] lg:gap-14">
          <div>
            <p className="eyebrow">An illustrated study companion</p>
            <h1 className="mt-3 font-serif text-4xl leading-[1.08] font-semibold tracking-tight text-balance text-foreground sm:text-5xl xl:text-[3.4rem]">
              Turn a boring study PDF into a comic you actually remember.
            </h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-ink-soft">
              Upload up to 20 pages. We find the main ideas, draw them as comic panels with page
              citations, and write a short exam summary &mdash; so revising feels like reading a
              story.
            </p>

            <div className="mt-8">
              <UploadForm />
            </div>
          </div>

          <figure className="mx-auto w-full max-w-xl lg:mt-10">
            <div className="rounded-xl border border-line bg-card p-1.5 shadow-[0_2px_4px_rgba(59,47,47,0.06),0_26px_50px_-32px_rgba(59,47,47,0.55)]">
              <div className="rounded-lg border border-ink/75 bg-card p-1.5">
                <div className="panel-frame">
                  <div className="panel-frame-inner">
                    <PanelArt
                      assets={SAMPLE_PANEL.assets}
                      dialogue={SAMPLE_PANEL.dialogue}
                      caption={SAMPLE_PANEL.caption}
                      diagram={SAMPLE_PANEL.diagram}
                    />
                  </div>
                </div>
              </div>
            </div>
            <figcaption className="mt-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-1 text-sm text-ink-soft">
              <span>
                <span className="font-medium text-foreground">A sample panel.</span> One idea, one
                page citation, two characters.
              </span>
              <span>p. 1</span>
            </figcaption>
          </figure>
        </div>

        <section aria-labelledby="how-it-works" className="mt-16 border-t border-line/80 pt-10 sm:mt-20">
          <div className="flex items-center gap-4">
            <h2 id="how-it-works" className="font-serif text-2xl font-semibold text-balance sm:text-3xl">
              From handout to comic in three steps
            </h2>
            <span aria-hidden="true" className="ornament-rule hidden flex-1 sm:flex" />
          </div>

          <ol className="mt-8 grid gap-6 sm:grid-cols-3 sm:gap-8">
            {STEPS.map((step, index) => {
              const Icon = step.icon
              return (
                <li key={step.title} className="flex gap-4">
                  <span
                    aria-hidden="true"
                    className="flex size-11 shrink-0 items-center justify-center rounded-full border border-ink/70 bg-card font-serif text-xl font-semibold text-primary"
                  >
                    {index + 1}
                  </span>
                  <div>
                    <h3 className="font-serif text-xl leading-snug font-semibold">
                      {step.title}
                    </h3>
                    <p className="mt-1.5 text-ink-soft">{step.body}</p>
                  </div>
                </li>
              )
            })}
          </ol>
        </section>
      </main>

      <footer className="border-t border-line/80">
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-1 px-5 py-6 text-sm text-ink-soft sm:flex-row sm:items-center sm:justify-between sm:px-8">
          <p>Comic Study &mdash; facts only from your PDF, every quote checked against its page.</p>
          <p>
            Character art: Open Peeps by Pablo Stanley (CC0, openpeeps.com).
          </p>
        </div>
      </footer>
    </div>
  )
}
