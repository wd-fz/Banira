import type { UiEngine } from '../../app/models'
import { advance } from '../liquid/core/spring'

type Family = 'spatial' | 'effects'
type Speed = 'fast' | 'default' | 'slow'
type Band = 'micro' | 'component' | 'page'
type Pair = readonly [number, number]
const response = (seconds: number, ratio: number): Pair => [(2 * Math.PI / seconds) ** 2, ratio]
const schemes = {
  md3e: {
    spatial: { fast: [800, .6], default: [380, .8], slow: [200, .8] },
    effects: { fast: [3800, 1], default: [1600, 1], slow: [800, 1] },
  },
  konsta: {
    spatial: { fast: response(.30, .78), default: response(.45, .98), slow: response(.50, 1) },
    effects: { fast: [3000, 1], default: [1350, 1], slow: [700, 1] },
  },
  miuix: {
    spatial: { fast: response(.26, .88), default: response(.36, .94), slow: response(.42, .98) },
    effects: { fast: [3600, 1], default: [1550, 1], slow: [760, 1] },
  },
} satisfies Record<Exclude<UiEngine, 'html'>, Record<Family, Record<Speed, Pair>>>
const bands: Record<Band, Pair> = { micro: [120, 200], component: [250, 400], page: [350, 550] }

export function springCurve([stiffness, ratio]: Pair) {
  const damping = 2 * ratio * Math.sqrt(stiffness)
  const state = { value: 0, target: 1, velocity: 0, stiffness, damping }
  const values = [0]
  for (let step = 1; step <= 120; step++) {
    advance(state, 1 / 120)
    values.push(Number(state.value.toFixed(4)))
    if (Math.abs(1 - state.value) < .002 && Math.abs(state.velocity) < .10) break
  }
  values[values.length - 1] = 1
  const natural = Math.round((values.length - 1) * 1000 / 120)
  return { stiffness, damping, natural, easing: 'linear(' + values.join(',') + ')',
    duration(band: Band) { const [min, max] = bands[band]; return Math.max(min, Math.min(max, natural)) } }
}

const supportsLinear = typeof CSS === 'undefined' || CSS.supports('animation-timing-function', 'linear(0, 1)')
const generated = new Map<string, ReturnType<typeof springCurve>>()
export function token(engine: UiEngine, family: Family, speed: Speed) {
  const styled = engine === 'html' ? 'md3e' : engine
  const key = [styled, family, speed].join('-')
  if (!generated.has(key)) {
    const curve = springCurve(schemes[styled][family][speed])
    if (!supportsLinear) curve.easing = 'cubic-bezier(.2,.8,.2,1)'
    generated.set(key, curve)
  }
  return generated.get(key)!
}

// Install once. The html selector supplies tokens to document transition pseudo-elements.
export function installMotionTokens() {
  const style = document.createElement('style')
  const rules = []
  for (const engine of Object.keys(schemes) as UiEngine[]) {
    const vars = []
    for (const family of ['spatial', 'effects'] as const) for (const speed of ['fast', 'default', 'slow'] as const) {
      const curve = token(engine, family, speed)
      const name = '--' + family + '-' + speed
      vars.push(name + ':' + curve.easing)
      for (const band of Object.keys(bands) as Band[]) vars.push(name + '-' + band + ':' + curve.duration(band) + 'ms')
    }
    rules.push('[data-ui-engine="' + engine + '"],html[data-motion-engine="' + engine + '"]{' + vars.join(';') + '}')
  }
  style.textContent = rules.join('\n')
  document.head.append(style)
}
