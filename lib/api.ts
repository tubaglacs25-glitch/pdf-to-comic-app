import type {
  ComicInfo,
  Concept,
  ConceptCreateInput,
  ConceptsGenerateResponse,
  DocumentInfo,
  Level,
  PanelsNextResponse,
  ShareOut,
  SummaryOut,
  Workspace,
} from './types'

export class ApiError extends Error {
  status: number
  code: string
  details?: unknown

  constructor(message: string, options: { status?: number; code?: string; details?: unknown } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = options.status ?? 0
    this.code = options.code ?? 'request_failed'
    this.details = options.details
  }
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message
  return 'Something went wrong. Please try again.'
}

interface ErrorEnvelope {
  error?: { code?: string; message?: string; details?: unknown }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, init)
  } catch {
    throw new ApiError("We couldn't reach the server. Check your connection and try again.", {
      code: 'network_error',
    })
  }

  if (response.status === 204) return undefined as T

  let body: unknown = null
  try {
    body = await response.json()
  } catch {
    body = null
  }

  if (!response.ok) {
    const error = (body as ErrorEnvelope | null)?.error
    const message =
      error?.message ||
      (response.status >= 500
        ? 'The server had a problem. Please try again in a moment.'
        : 'That request did not work. Please try again.')
    throw new ApiError(message, {
      status: response.status,
      code: error?.code,
      details: error?.details,
    })
  }

  return body as T
}

function jsonInit(method: string, payload?: unknown): RequestInit {
  return {
    method,
    headers: payload === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: payload === undefined ? undefined : JSON.stringify(payload),
  }
}

export function workspaceKey(comicId: string, level: Level): string {
  return `/api/comics/${encodeURIComponent(comicId)}?level=${level}`
}

export async function fetchWorkspace(url: string): Promise<Workspace> {
  return request<Workspace>(url)
}

export const api = {
  uploadDocument(file: File): Promise<DocumentInfo> {
    const form = new FormData()
    form.append('file', file)
    return request<DocumentInfo>('/api/documents', { method: 'POST', body: form })
  },

  createComic(documentId: string): Promise<ComicInfo> {
    return request<ComicInfo>('/api/comics', jsonInit('POST', { document_id: documentId }))
  },

  generateConcepts(comicId: string, level: Level): Promise<ConceptsGenerateResponse> {
    return request<ConceptsGenerateResponse>(
      `/api/comics/${encodeURIComponent(comicId)}/concepts/generate`,
      jsonInit('POST', { level }),
    )
  },

  addConcept(comicId: string, level: Level, input: ConceptCreateInput): Promise<Concept> {
    return request<Concept>(
      `/api/comics/${encodeURIComponent(comicId)}/concepts`,
      jsonInit('POST', { level, ...input }),
    )
  },

  deleteConcept(conceptId: string): Promise<void> {
    return request<void>(`/api/concepts/${encodeURIComponent(conceptId)}`, { method: 'DELETE' })
  },

  generateNextPanels(comicId: string, level: Level): Promise<PanelsNextResponse> {
    return request<PanelsNextResponse>(
      `/api/comics/${encodeURIComponent(comicId)}/panels/next`,
      jsonInit('POST', { level }),
    )
  },

  generateSummary(comicId: string, level: Level): Promise<SummaryOut> {
    return request<SummaryOut>(
      `/api/comics/${encodeURIComponent(comicId)}/summary`,
      jsonInit('POST', { level }),
    )
  },

  createShare(comicId: string, level: Level): Promise<ShareOut> {
    return request<ShareOut>(
      `/api/comics/${encodeURIComponent(comicId)}/share`,
      jsonInit('POST', { level }),
    )
  },

  deleteShare(comicId: string): Promise<void> {
    return request<void>(`/api/comics/${encodeURIComponent(comicId)}/share`, { method: 'DELETE' })
  },
}
