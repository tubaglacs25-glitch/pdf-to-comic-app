import { type CSSProperties } from 'react'
import { ArrowDown, ArrowRight, RotateCw } from 'lucide-react'
import type { PanelDiagram } from '@/lib/types'

const NODE_TONES: CSSProperties[] = [
  { '--node-bg': 'var(--sage-soft)', '--node-border': 'var(--sage)' } as CSSProperties,
  { '--node-bg': 'var(--mustard-soft)', '--node-border': 'var(--mustard)' } as CSSProperties,
  { '--node-bg': 'var(--terracotta-soft)', '--node-border': 'var(--primary)' } as CSSProperties,
]

function edgeLabel(diagram: PanelDiagram, from: string, to: string): string {
  const edge = (diagram.edges ?? []).find((item) => item.from === from && item.to === to)
  return edge?.label ?? ''
}

export function PanelDiagramArt({
  diagram,
  style,
}: {
  diagram: PanelDiagram
  style?: CSSProperties
}) {
  const nodes = diagram.nodes ?? []
  const type =
    diagram.type === 'cycle' || diagram.type === 'layers' || diagram.type === 'compare'
      ? diagram.type
      : 'flow'
  const vertical = type === 'layers'
  const Arrow = vertical ? ArrowDown : ArrowRight
  const last = nodes[nodes.length - 1]
  const first = nodes[0]
  const closing =
    type === 'cycle' && last && first
      ? edgeLabel(diagram, last.id, first.id) || 'goes back to the start'
      : ''

  return (
    <div className="comic-diagram" style={style}>
      {diagram.title ? <p className="comic-diagram-title">{diagram.title}</p> : null}
      <div className="comic-diagram-body" data-type={type}>
        {nodes.map((node, index) => {
          const nodeCard = (
            <div
              className="comic-diagram-node"
              style={NODE_TONES[index % NODE_TONES.length]}
            >
              <strong>{node.label}</strong>
              {node.detail ? <span>{node.detail}</span> : null}
            </div>
          )
          if (index === 0 || type === 'compare') {
            return (
              <div key={node.id || index} className="comic-diagram-item">
                {nodeCard}
              </div>
            )
          }
          const label = edgeLabel(diagram, nodes[index - 1].id, node.id)
          return (
            // The arrow travels with its target node, so wrapped rows never end on a bare arrow.
            <div key={node.id || index} className="comic-diagram-step">
              <span className="comic-diagram-arrow" aria-hidden="true">
                {label ? <em className="comic-diagram-arrow-label">{label}</em> : null}
                <Arrow />
              </span>
              {nodeCard}
            </div>
          )
        })}
      </div>
      {closing ? (
        <p className="comic-diagram-cycle">
          <RotateCw aria-hidden="true" />
          <span>{closing}</span>
        </p>
      ) : null}
    </div>
  )
}
