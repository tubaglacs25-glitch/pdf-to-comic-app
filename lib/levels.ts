import type { Level } from './types'

export const DEFAULT_LEVEL: Level = 'little'

export const LEVEL_OPTIONS: { value: Level; label: string; hint: string }[] = [
  {
    value: 'eli2',
    label: "Explain like I'm 2",
    hint: 'Tiny words and playful comparisons.',
  },
  {
    value: 'little',
    label: 'I know a little bit',
    hint: 'Plain language with key terms defined.',
  },
  {
    value: 'revising',
    label: "I'm revising",
    hint: 'Exact terms and exam-ready facts.',
  },
]

export function isLevel(value: unknown): value is Level {
  return value === 'eli2' || value === 'little' || value === 'revising'
}

export function levelLabel(level: Level): string {
  return LEVEL_OPTIONS.find((option) => option.value === level)?.label ?? level
}

export function pageWord(count: number): string {
  return `${count} page${count === 1 ? '' : 's'}`
}
