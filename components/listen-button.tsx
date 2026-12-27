'use client'

import { useEffect, useState } from 'react'
import { Square, Volume2 } from 'lucide-react'
import type { Panel, SharedPanel } from '@/lib/types'

/** Reads panels aloud with the browser's built-in voice (free, no API key). */
export function ListenButton({ panels, label }: { panels: (Panel | SharedPanel)[]; label: string }) {
  const [playing, setPlaying] = useState(false)

  useEffect(() => () => window.speechSynthesis?.cancel(), [])

  function toggle() {
    const synth = window.speechSynthesis
    if (!synth) return alert('This browser cannot read aloud. Try Chrome or Edge.')
    const wasPlaying = playing
    synth.cancel()
    setPlaying(false)
    if (wasPlaying) return

    // Short separate lines: long utterances can stop halfway in some browsers.
    const lines = panels.flatMap((p) => [
      { text: p.caption, pitch: 1 },
      ...p.dialogue.map((d) => ({ text: d.text, pitch: d.speaker === 'mira' ? 1.3 : 0.85 })),
      { text: p.narration, pitch: 1 },
    ]).filter((line) => line.text)

    lines.forEach((line, i) => {
      const u = new SpeechSynthesisUtterance(line.text)
      u.lang = 'en-IN'
      u.pitch = line.pitch
      u.rate = 0.95
      if (i === lines.length - 1) u.onend = () => setPlaying(false)
      u.onerror = () => setPlaying(false)
      synth.speak(u)
    })
    setPlaying(true)
  }

  return (
    <button type="button" onClick={toggle} className="btn btn-outline btn-sm rounded-full">
      {playing ? <Square className="size-4" aria-hidden="true" /> : <Volume2 className="size-4" aria-hidden="true" />}
      {playing ? 'Stop' : label}
    </button>
  )
}
