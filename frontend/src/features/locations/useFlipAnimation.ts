import { useEffect, useLayoutEffect, useRef } from 'react'
import type { FishingLocation } from './locationTypes'

const DURATION = 520
const STAGGER = 45
const EASING = 'cubic-bezier(0.22, 1, 0.36, 1)'

type Snapshot = { x: number; y: number; index: number }

// Čista layout pozicija u koordinatama dokumenta (bez trenutnog transforma i scrolla).
function readPosition(element: HTMLElement) {
  const rect = element.getBoundingClientRect()
  const matrix = new DOMMatrixReadOnly(getComputedStyle(element).transform)
  return {
    x: rect.left - matrix.m41 + window.scrollX,
    y: rect.top - matrix.m42 + window.scrollY,
    tx: matrix.m41, // trenutni vizuelni pomak ako je animacija u toku
    ty: matrix.m42,
  }
}

export function useFlipAnimation(orderedLocations: FishingLocation[]) {
  const cardElements = useRef(new Map<string, HTMLDivElement>())
  const snapshots = useRef(new Map<string, Snapshot>())
  const animations = useRef(new Map<string, Animation>())

  useLayoutEffect(() => {
    const next = new Map<string, Snapshot>()
    const moving: {
      id: string
      element: HTMLDivElement
      dx: number
      dy: number
    }[] = []

    // 1. Pročitaj sve prije bilo kakvog mijenjanja stila.
    orderedLocations.forEach((location, index) => {
      const element = cardElements.current.get(location.id)
      if (!element) return

      const position = readPosition(element)
      next.set(location.id, { x: position.x, y: position.y, index })

      const previous = snapshots.current.get(location.id)
      // Animiramo samo kartice kojima se promijenilo mjesto u poretku.
      if (!previous || previous.index === index) return

      moving.push({
        id: location.id,
        element,
        // stara layout pozicija + trenutni pomak (ako je prethodna animacija još trajala)
        dx: previous.x + position.tx - position.x,
        dy: previous.y + position.ty - position.y,
      })
    })

    // 2. Pokreni kaskadu: kartice se pokreću redom, po novom indeksu.
    moving.forEach(({ id, element, dx, dy }, rank) => {
      animations.current.get(id)?.cancel()
      animations.current.delete(id)

      if (Math.abs(dx) < 1 && Math.abs(dy) < 1) {
        element.style.zIndex = ''
        return
      }

      element.style.zIndex = '1'
      const animation = element.animate(
        [
          { transform: `translate(${dx}px, ${dy}px)` },
          { transform: 'translate(0px, 0px)' },
        ],
        {
          duration: DURATION,
          delay: rank * STAGGER,
          easing: EASING,
          fill: 'backwards', // drži početnu poziciju tokom zadrške
        },
      )
      animations.current.set(id, animation)

      const cleanup = () => {
        if (animations.current.get(id) === animation) {
          animations.current.delete(id)
          element.style.zIndex = ''
        }
      }
      animation.onfinish = cleanup
      animation.oncancel = cleanup
    })

    // 3. Novo stanje postaje osnova za sljedeću promjenu.
    snapshots.current = next
  }, [orderedLocations])

  // Ako se layout promijeni bez promjene poretka (resize), osvježi pozicije
  // da sljedeća animacija ne krene sa zastarjelih koordinata.
  useEffect(() => {
    const refresh = () => {
      snapshots.current.forEach((snapshot, id) => {
        const element = cardElements.current.get(id)
        if (!element) return
        const position = readPosition(element)
        snapshot.x = position.x
        snapshot.y = position.y
      })
    }
    window.addEventListener('resize', refresh)
    return () => window.removeEventListener('resize', refresh)
  }, [])

  return cardElements
}