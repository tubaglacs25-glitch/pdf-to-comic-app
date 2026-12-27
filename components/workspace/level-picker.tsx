'use client'

import { useId } from 'react'
import { LEVEL_OPTIONS } from '@/lib/levels'
import type { Level } from '@/lib/types'
import { cn } from '@/lib/utils'

interface LevelPickerProps {
  value: Level
  onChange: (level: Level) => void
  disabled?: boolean
}

export function LevelPicker({ value, onChange, disabled = false }: LevelPickerProps) {
  const name = useId()
  return (
    <fieldset disabled={disabled} aria-describedby={`${name}-hint`} className="min-w-0">
      <legend className="eyebrow">Reading level</legend>
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        {LEVEL_OPTIONS.map((option) => {
          const active = option.value === value
          return (
            <label
              key={option.value}
              className={cn(
                'relative flex cursor-pointer items-start gap-3 rounded-lg border-2 bg-card px-4 py-3 transition-colors',
                'has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring',
                active ? 'border-primary' : 'border-line hover:border-ink/60',
                disabled && 'cursor-not-allowed opacity-70',
              )}
            >
              <input
                type="radio"
                name={name}
                value={option.value}
                checked={active}
                disabled={disabled}
                onChange={() => onChange(option.value)}
                className="sr-only"
              />
              <span
                aria-hidden="true"
                className={cn(
                  'mt-1 flex size-4 shrink-0 items-center justify-center rounded-full border-2',
                  active ? 'border-primary' : 'border-input',
                )}
              >
                {active ? <span className="size-2 rounded-full bg-primary" /> : null}
              </span>
              <span className="min-w-0">
                <span className="block font-serif text-base leading-snug font-semibold text-foreground">
                  {option.label}
                </span>
                <span className="mt-0.5 block text-sm leading-snug text-ink-soft">
                  {option.hint}
                </span>
              </span>
            </label>
          )
        })}
      </div>
      <p id={`${name}-hint`} className="mt-2 text-sm text-ink-soft">
        Change it any time &mdash; each level gets its own ideas, panels and summary.
      </p>
    </fieldset>
  )
}
