import type { DialogueLine, PanelAssets, PanelDiagram } from './types'

export interface PanelArtData {
  assets: PanelAssets
  dialogue: DialogueLine[]
  caption: string
  diagram: PanelDiagram | null
}

/** One finished panel used on the home page, built from the same manifest assets as real panels. */
export const SAMPLE_PANEL: PanelArtData = {
  caption: 'Photosynthesis is how plants turn light into sugar.',
  dialogue: [{ speaker: 'mira', text: 'Plants make their own food from sunlight!' }],
  diagram: null,
  assets: {
    bubble_style: 'speech',
    background: {
      id: 'classroom',
      svg: '/assets/openpeeps/backgrounds/classroom.svg',
      png: '/assets/openpeeps/backgrounds/classroom.png',
    },
    characters: [
      {
        id: 'mira',
        pose: 'explain',
        expression: 'happy',
        svg: '/assets/openpeeps/characters/mira/explain_happy.svg',
        png: '/assets/openpeeps/characters/mira/explain_happy.png',
      },
    ],
    prop: {
      id: 'bulb',
      svg: '/assets/openpeeps/props/bulb.svg',
      png: '/assets/openpeeps/props/bulb.png',
    },
    layout: {
      id: 'wide_single',
      kind: 'scene',
      slots: {
        character_1: { x: 0.04, y: 0.16, w: 0.5, h: 0.84 },
        bubble_1: { x: 0.56, y: 0.07, w: 0.39, h: 0.32 },
        bubble_2: { x: 0.6, y: 0.44, w: 0.35, h: 0.24 },
        prop: { x: 0.6, y: 0.69, w: 0.12, h: 0.15 },
        caption: { x: 0.04, y: 0.84, w: 0.94, h: 0.12 },
      },
    },
  },
}
