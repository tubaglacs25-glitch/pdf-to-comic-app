import type { CSSProperties } from 'react'
import type { DialogueLine, PanelAssets, PanelDiagram, SlotRect } from '@/lib/types'
import { PanelDiagramArt } from './panel-diagram'

type TailSide = 'bottom-left' | 'bottom-center' | 'bottom-right' | 'left' | 'right'

interface PanelArtProps {
  assets: PanelAssets
  dialogue?: DialogueLine[]
  caption?: string
  diagram?: PanelDiagram | null
}

function slotStyle(slot: SlotRect | undefined): CSSProperties | undefined {
  if (!slot) return undefined
  return {
    left: `${slot.x * 100}%`,
    top: `${slot.y * 100}%`,
    width: `${slot.w * 100}%`,
    height: `${slot.h * 100}%`,
  }
}

function bubbleSide(bubble: SlotRect, character: SlotRect | undefined): TailSide {
  if (!character) return 'bottom-left'
  const bubbleCenter = bubble.x + bubble.w / 2
  const characterCenter = character.x + character.w / 2
  const bubbleSitsAbove = bubble.y + bubble.h <= character.y + 0.1

  if (bubbleSitsAbove) {
    if (characterCenter < bubbleCenter - 0.12) return 'bottom-left'
    if (characterCenter > bubbleCenter + 0.12) return 'bottom-right'
    return 'bottom-center'
  }
  if (characterCenter < bubbleCenter) return 'left'
  if (characterCenter > bubbleCenter) return 'right'
  return 'bottom-center'
}

function speakerName(id: string): string {
  return id ? id[0].toUpperCase() + id.slice(1) : 'Speaker'
}

function bubbleStyleName(style: string | undefined): 'speech' | 'thought' | 'caption' {
  if (style === 'thought' || style === 'caption') return style
  return 'speech'
}

function describePanel({ dialogue = [], caption, diagram }: PanelArtProps): string {
  const parts: string[] = []
  if (caption) parts.push(caption)
  for (const line of dialogue) {
    if (line.text) parts.push(`${speakerName(line.speaker)} says: ${line.text}`)
  }
  if (diagram) {
    const labels = (diagram.nodes ?? []).map((node) => node.label).filter(Boolean)
    if (diagram.title) parts.push(`Diagram: ${diagram.title}.`)
    if (labels.length) parts.push(`Steps: ${labels.join(', ')}.`)
  }
  return parts.join(' ') || 'Comic panel illustration'
}

export function PanelArt(props: PanelArtProps) {
  const { assets, caption = '' } = props
  const dialogue = props.dialogue ?? []
  const diagram = props.diagram ?? null
  const slots = assets?.layout?.slots ?? {}
  const characters = Array.isArray(assets?.characters) ? assets.characters : []
  const background = assets?.background
  const prop = assets?.prop
  const captionSlot = slots.caption
  const diagramSlot = slots.diagram
  const bubbles = dialogue.filter((line) => line.text).slice(0, 2)
  const style = bubbleStyleName(assets?.bubble_style)

  return (
    <div className="comic-art" role="img" aria-label={describePanel(props)}>
      {background?.png || background?.svg ? (
        <img
          src={background.png || background.svg}
          alt=""
          className="pointer-events-none absolute inset-0 h-full w-full object-cover select-none"
          draggable={false}
        />
      ) : null}

      {prop?.png && slots.prop ? (
        <img
          src={prop.png}
          alt=""
          className="comic-art-layer pointer-events-none select-none"
          style={{ ...slotStyle(slots.prop), objectPosition: 'center' }}
          draggable={false}
        />
      ) : null}

      {characters.map((character, index) => {
        const slot = slots[`character_${index + 1}`]
        const src = character.png || character.svg
        if (!src || !slot) return null
        return (
          <img
            key={`${character.id}-${index}`}
            src={src}
            alt=""
            className="comic-art-layer pointer-events-none select-none"
            style={slotStyle(slot)}
            draggable={false}
          />
        )
      })}

      {diagram && diagramSlot ? <PanelDiagramArt diagram={diagram} style={slotStyle(diagramSlot)} /> : null}

      {bubbles.map((line, index) => {
        const slot = slots[`bubble_${index + 1}`]
        if (!slot) return null
        const speakerIndex = characters.findIndex((character) => character.id === line.speaker)
        const characterSlot =
          slots[`character_${Math.max(0, speakerIndex) + 1}`] ?? slots.character_1
        const side = bubbleSide(slot, characterSlot)

        return (
          <div key={index} className="comic-bubble" style={slotStyle(slot)}>
            <div className="comic-bubble-card" data-style={style}>
              <p>{line.text}</p>
              <span className="comic-bubble-tail" data-side={side} aria-hidden="true" />
              <span className="comic-bubble-mask" data-side={side} aria-hidden="true" />
              {style === 'thought' ? (
                <span className="comic-bubble-thought" data-side={side} aria-hidden="true" />
              ) : null}
            </div>
          </div>
        )
      })}

      {caption && captionSlot ? (
        <div className="comic-caption" style={slotStyle(captionSlot)}>
          <p>{caption}</p>
        </div>
      ) : null}
    </div>
  )
}
