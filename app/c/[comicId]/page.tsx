import type { Metadata } from 'next'
import { Workspace } from '@/components/workspace/workspace'
import { DEFAULT_LEVEL, isLevel } from '@/lib/levels'

export const metadata: Metadata = {
  title: 'Your comic',
}

export default async function ComicPage({
  params,
  searchParams,
}: {
  params: Promise<{ comicId: string }>
  searchParams: Promise<{ level?: string | string[] }>
}) {
  const { comicId } = await params
  const query = await searchParams
  const requested = Array.isArray(query.level) ? query.level[0] : query.level
  const initialLevel = isLevel(requested) ? requested : DEFAULT_LEVEL

  return <Workspace comicId={comicId} initialLevel={initialLevel} />
}
