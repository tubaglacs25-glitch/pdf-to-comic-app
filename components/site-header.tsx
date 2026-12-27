import Link from 'next/link'

export function SiteHeader() {
  return (
    <header className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-5 py-5 sm:px-8 sm:py-7">
      <Link
        href="/"
        className="inline-flex items-baseline gap-2.5 rounded-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background focus-visible:outline-none"
      >
        <span className="font-serif text-2xl font-bold tracking-tight text-foreground transition-colors hover:text-primary">
          Comic Study
        </span>
        <span className="hidden font-hand text-lg text-ink-soft sm:inline">illustrated notes</span>
      </Link>
      <p className="text-sm text-ink-soft">PDF to comic</p>
    </header>
  )
}
