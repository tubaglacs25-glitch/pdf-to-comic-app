export type Level = 'eli2' | 'little' | 'revising'
export type Importance = 'core' | 'supporting' | 'detail'
export type CitationStatus = 'verified' | 'corrected_page' | 'flagged' | 'unverified'
export type SummaryCitationStatus = 'verified' | 'corrected_page' | 'unverified'
export type PanelKind = 'scene' | 'diagram'
export type DiagramType = 'flow' | 'cycle' | 'layers' | 'compare'

export interface DocumentInfo {
  document_id: string
  filename: string
  pdf_hash: string
  page_count: number
  status: 'ok'
  pages_without_text: number
  created_at: string
}

export interface ComicInfo {
  id: string
  document_id: string
  title: string
  page_count: number
  created_at: string
}

export interface Concept {
  id: string
  comic_id: string
  level: Level
  position: number
  title: string
  simple_meaning: string
  literal_meaning: string
  page_number: number
  quote: string
  importance: Importance
  source: 'ai' | 'user'
  citation_status: CitationStatus
  citation_note: string | null
  created_at: string
}

export interface ConceptCreateInput {
  title: string
  simple_meaning: string
  literal_meaning: string
  page_number: number
  quote: string
  importance: Importance
}

export interface SlotRect {
  x: number
  y: number
  w: number
  h: number
}

export interface ResolvedCharacter {
  id: string
  pose: string
  expression: string
  svg: string
  png: string
}

export interface ResolvedBackground {
  id: string
  svg: string
  png: string
}

export interface ResolvedProp {
  id: string
  svg?: string
  png?: string
}

export interface ResolvedLayout {
  id: string
  kind: 'scene' | 'diagram'
  slots: Record<string, SlotRect>
}

export interface PanelAssets {
  characters: ResolvedCharacter[]
  background: ResolvedBackground
  prop?: ResolvedProp
  layout: ResolvedLayout
  bubble_style: string
  adjusted?: string[]
}

export interface DialogueLine {
  speaker: string
  text: string
}

export interface DiagramNode {
  id: string
  label: string
  detail?: string
}

export interface DiagramEdge {
  from: string
  to: string
  label?: string
}

export interface PanelDiagram {
  type: DiagramType
  title: string
  nodes: DiagramNode[]
  edges: DiagramEdge[]
}

export interface Panel {
  id: string
  comic_id: string
  concept_id: string
  level: Level
  position: number
  kind: PanelKind
  caption: string
  dialogue: DialogueLine[]
  narration: string
  what_it_really_means: string
  page_number: number
  quote: string
  citation_status: CitationStatus
  citation_note: string | null
  assets: PanelAssets
  diagram: PanelDiagram | null
  created_at: string
}

export interface SharedPanel {
  position: number
  kind: PanelKind
  caption: string
  dialogue: DialogueLine[]
  narration: string
  what_it_really_means: string
  page_number: number
  quote: string
  citation_status: CitationStatus
  citation_note: string | null
  assets: PanelAssets
  diagram: PanelDiagram | null
}

export interface Progress {
  generated: number
  total: number
}

export interface Takeaway {
  text: string
  page_number: number
  quote: string | null
  citation_status: SummaryCitationStatus
  citation_note: string | null
}

export interface SummaryPayload {
  takeaways: Takeaway[]
  created_at: string
}

export interface SummaryOut extends SummaryPayload {
  comic_id: string
  level: Level
  cached: boolean
}

export interface ShareInfo {
  exists: boolean
  url: string | null
  created_at: string | null
}

export interface ShareOut {
  token: string
  url: string
  level: Level
  created_at: string
}

export interface Workspace {
  comic: ComicInfo
  level: Level
  concepts: Concept[]
  panels: Panel[]
  progress: Progress
  summary: SummaryPayload | null
  video: Record<string, unknown> | null
  share: ShareInfo
  video_available: boolean
}

export interface ShareView {
  title: string
  level: Level
  page_count: number
  panels: SharedPanel[]
  summary: SummaryPayload | null
}

export interface ConceptsGenerateResponse {
  comic_id: string
  level: Level
  title: string
  concepts: Concept[]
  cached: boolean
}

export interface PanelsNextResponse {
  comic_id: string
  level: Level
  panels: Panel[]
  progress: Progress
  done: boolean
}
