import { advance } from '../liquid/core/spring'
import { beginMotion } from './activity'

/**
 * One spring animator for every moving part of the workbench.
 *
 * Each element keeps a small physical state per channel (position, scale,
 * opacity): where it is, how fast it moves and where it is heading. A motion
 * is solved analytically and played as a WAAPI animation of `transform` and
 * `opacity` with linear keyframes, so the compositor runs it off the main
 * thread. Calling `springTo` again while it moves reads the exact position and
 * velocity at that instant from the solution and continues from there: a
 * route, dialog or indicator interrupted halfway turns around without a jump
 * or a stall, as a native spring does.
 */

export type Channel = 'x' | 'y' | 'scale' | 'sx' | 'sy' | 'opacity'
export type Values = Partial<Record<Channel, number>>
/** Stiffness and damping, mass 1 (see tokens.ts). */
export interface SpringParams { stiffness: number; damping: number }

const channels: Channel[] = ['x', 'y', 'scale', 'sx', 'sy', 'opacity']
const rest: Record<Channel, number> = { x: 0, y: 0, scale: 1, sx: 1, sy: 1, opacity: 1 }
// Settled once within these of the target, in the channel's unit and unit per second.
const precision: Record<Channel, [number, number]> = {
  x: [.25, 6], y: [.25, 6], scale: [.0015, .02], sx: [.0015, .02], sy: [.0015, .02], opacity: [.004, .05],
}
const FRAME = 1 / 60

interface Track { from: number; to: number; velocity: number; spring: SpringParams; start: number; settle: number }
interface State {
  tracks: Partial<Record<Channel, Track>>
  animation?: Animation
  release?: () => void
  resolve?: (finished: boolean) => void
}
const states = new WeakMap<Element, State>()

function solve(track: Track, seconds: number) {
  const state = { value: track.from, target: track.to, velocity: track.velocity, stiffness: track.spring.stiffness, damping: track.spring.damping }
  if (seconds > 0) advance(state, seconds)
  return state
}

function settleTime(track: Track, channel: Channel) {
  const [distance, speed] = precision[channel]
  if (Math.abs(track.from - track.to) < distance && Math.abs(track.velocity) < speed) return 0
  for (let t = FRAME; t < 4; t += FRAME) {
    const s = solve(track, t)
    if (Math.abs(s.value - track.to) < distance && Math.abs(s.velocity) < speed) return t
  }
  return 4
}

/** Where each channel is now, and how fast it is moving, including any spring in flight. */
export function sample(element: Element, now = performance.now()) {
  const state = states.get(element)
  const value = { ...rest }, velocity: Record<Channel, number> = { x: 0, y: 0, scale: 0, sx: 0, sy: 0, opacity: 0 }
  for (const channel of channels) {
    const track = state?.tracks[channel]
    if (!track) continue
    const elapsed = (now - track.start) / 1000
    if (elapsed <= 0) { value[channel] = track.from; velocity[channel] = 0; continue }
    if (elapsed >= track.settle) { value[channel] = track.to; continue }
    const s = solve(track, elapsed)
    value[channel] = s.value
    velocity[channel] = s.velocity
  }
  return { value, velocity }
}

function compose(v: Record<Channel, number>) {
  const sx = v.scale * v.sx, sy = v.scale * v.sy
  const parts = []
  if (v.x || v.y) parts.push('translate3d(' + round(v.x) + 'px,' + round(v.y) + 'px,0)')
  if (sx !== 1 || sy !== 1) parts.push('scale(' + round(sx, 4) + ',' + round(sy, 4) + ')')
  return parts.join(' ') || 'none'
}
const round = (n: number, digits = 2) => Math.round(n * 10 ** digits) / 10 ** digits

function paint(element: HTMLElement, v: Record<Channel, number>) {
  const transform = compose(v)
  if (transform === 'none') element.style.removeProperty('transform')
  else element.style.transform = transform
  if (v.opacity >= .999) element.style.removeProperty('opacity')
  else element.style.opacity = String(round(v.opacity, 3))
}

function settleState(element: HTMLElement, state: State, finished: boolean) {
  state.animation = undefined
  element.style.removeProperty('will-change')
  state.release?.()
  state.release = undefined
  const resolve = state.resolve
  state.resolve = undefined
  resolve?.(finished)
}

export interface SpringOptions {
  /** Spring for position and scale. */
  spatial: SpringParams
  /** Spring for opacity (defaults to `spatial`). */
  effects?: SpringParams
  /** Start here instead of the current state, at rest unless `velocity` says otherwise. */
  from?: Values
  velocity?: Values
  /** Names the WAAPI animation, so tests and tools can tell motions apart. */
  id?: string
  /** Holds the starting pose this long (ms) before moving. */
  delay?: number
  /** Marks the element as moving, so heavy materials can rest (default true). */
  track?: boolean
}

/**
 * Springs `element` to `target`. Channels left out keep heading where they
 * were going. Resolves true when it settles, false if another motion took over
 * or it was stopped.
 */
export function springTo(element: HTMLElement, target: Values, options: SpringOptions): Promise<boolean> {
  const now = performance.now()
  const delay = Math.max(0, options.delay ?? 0)
  const previous = states.get(element)
  const { value, velocity } = sample(element, now)
  const state: State = { tracks: {} }
  let duration = 0
  for (const channel of channels) {
    const before = previous?.tracks[channel]
    const to = target[channel] ?? before?.to
    const from = options.from?.[channel]
    if (to === undefined && from === undefined) continue
    const track: Track = {
      from: from ?? value[channel],
      to: to ?? rest[channel],
      velocity: options.velocity?.[channel] ?? (from === undefined ? velocity[channel] : 0),
      spring: channel === 'opacity' ? options.effects ?? options.spatial : options.spatial,
      start: now + delay,
      settle: 0,
    }
    track.settle = settleTime(track, channel)
    state.tracks[channel] = track
    duration = Math.max(duration, track.settle)
  }

  // The new motion starts before the old one is cancelled, so no frame shows neither.
  const frames: Keyframe[] = []
  const steps = Math.max(1, Math.ceil(duration / FRAME))
  for (let i = 0; i <= steps; i++) {
    const t = Math.min(duration, i * FRAME)
    const v = { ...rest }
    for (const channel of channels) {
      const track = state.tracks[channel]
      if (track) v[channel] = t >= track.settle ? track.to : solve(track, t).value
    }
    frames.push({ transform: compose(v), opacity: round(v.opacity, 3), offset: duration ? t / duration : 1 })
  }
  const final = { ...rest }
  for (const channel of channels) final[channel] = state.tracks[channel]?.to ?? rest[channel]

  if (previous?.animation) {
    const old = previous.animation
    previous.animation = undefined
    previous.release?.()
    previous.release = undefined
    previous.resolve?.(false)
    previous.resolve = undefined
    queueMicrotask(() => old.cancel())
  }
  states.set(element, state)
  if (!duration) {
    paint(element, final)
    return Promise.resolve(true)
  }

  element.style.willChange = 'transform, opacity'
  if (options.track !== false) state.release = beginMotion(element)
  const animation = element.animate(frames, { duration: duration * 1000, delay, easing: 'linear', fill: 'both' })
  if (options.id) animation.id = options.id
  state.animation = animation
  return new Promise(resolve => {
    state.resolve = resolve
    animation.finished.then(() => {
      if (state.animation !== animation) return
      paint(element, final)
      animation.cancel()
      settleState(element, state, true)
    }, () => { if (state.animation === animation) settleState(element, state, false) })
  })
}

/** Puts `element` at `values` at once, ending any motion. */
export function place(element: HTMLElement, values: Values) {
  stop(element)
  const v = { ...rest, ...values }
  const state: State = { tracks: {} }
  const now = performance.now()
  for (const channel of channels) if (values[channel] !== undefined) {
    state.tracks[channel] = { from: v[channel], to: v[channel], velocity: 0, spring: { stiffness: 1, damping: 1 }, start: now, settle: 0 }
  }
  states.set(element, state)
  paint(element, v)
}

/** Ends any motion where it is now, and keeps that pose. */
export function stop(element: HTMLElement) {
  const state = states.get(element)
  if (!state) return
  const { value } = sample(element)
  const animation = state.animation
  state.animation = undefined
  paint(element, value)
  animation?.cancel()
  settleState(element, state, false)
  for (const channel of channels) {
    const track = state.tracks[channel]
    if (track) Object.assign(track, { from: value[channel], to: value[channel], velocity: 0, settle: 0 })
  }
}

/** Ends any motion and removes every trace of it from the element. */
export function reset(element: HTMLElement) {
  stop(element)
  states.delete(element)
  element.style.removeProperty('transform')
  element.style.removeProperty('opacity')
}

export const isMoving = (element: Element) => Boolean(states.get(element)?.animation)
