import { onBeforeUnmount, watch } from 'vue'
import type { Ref } from 'vue'

// Refraction for Liquid Glass, after LiquidUI's lens: what's behind the glass
// is bent as light is through a rounded bezel, straight in from the rim, most
// at the very edge, across a band three tenths of the shorter side wide (36px
// at most). The bend is an SVG displacement map drawn for the element's own
// size and shape, used as a backdrop filter. Only Chromium draws SVG filters
// in backdrop-filter; elsewhere the glass keeps its frost and rim without it.

const svgNs = 'http://www.w3.org/2000/svg'
let host: SVGSVGElement | null = null
let serial = 0

export function canRefract() {
  if (typeof window === 'undefined' || typeof CSS === 'undefined') return false
  const brands = (navigator as Navigator & { userAgentData?: { brands?: { brand: string }[] } }).userAgentData?.brands
  const chromium = brands?.some(item => item.brand === 'Chromium') ?? false
  return chromium
    && CSS.supports('backdrop-filter', 'url(#a) blur(1px)')
    && !matchMedia('(prefers-reduced-transparency: reduce)').matches
}

function filterHost() {
  if (host?.isConnected) return host
  host = document.createElementNS(svgNs, 'svg')
  host.setAttribute('aria-hidden', 'true')
  host.setAttribute('width', '0')
  host.setAttribute('height', '0')
  host.style.position = 'absolute'
  host.style.pointerEvents = 'none'
  document.body.append(host)
  return host
}

const smooth = (t: number) => t * t * (3 - 2 * t)

/**
 * The displacement map for a rounded rectangle: red is the push along x and
 * green along y, 128 meaning none. Inside the bezel band each point samples
 * the backdrop from further in, against the rim's outward normal, which
 * magnifies it toward the edge as a convex lens does (and never reads past
 * the element, where a backdrop filter has nothing to show).
 */
export function bezelMap(width: number, height: number, radius: number) {
  const w = Math.max(1, Math.round(width))
  const h = Math.max(1, Math.round(height))
  const data = new Uint8ClampedArray(w * h * 4)
  const halfW = w / 2
  const halfH = h / 2
  const r = Math.min(radius, halfW, halfH)
  const band = Math.min(36, 0.3 * Math.min(w, h))
  for (let row = 0; row < h; row++) {
    const y = row + 0.5 - halfH
    for (let col = 0; col < w; col++) {
      const x = col + 0.5 - halfW
      // Signed distance to the rounded rectangle and its outward normal.
      const qx = Math.abs(x) - (halfW - r)
      const qy = Math.abs(y) - (halfH - r)
      let nx: number
      let ny: number
      let distance: number
      if (qx > 0 && qy > 0) {
        const length = Math.hypot(qx, qy) || 1
        distance = length - r
        nx = qx / length
        ny = qy / length
      } else if (qx > qy) {
        distance = qx - r
        nx = 1
        ny = 0
      } else {
        distance = qy - r
        nx = 0
        ny = 1
      }
      const depth = -distance
      const strength = depth >= 0 && depth < band ? smooth(1 - depth / band) : 0
      const i = (row * w + col) * 4
      data[i] = 128 - Math.round(127 * strength * nx * Math.sign(x || 1))
      data[i + 1] = 128 - Math.round(127 * strength * ny * Math.sign(y || 1))
      data[i + 2] = 128
      data[i + 3] = 255
    }
  }
  return { width: w, height: h, data }
}

function mapUrl(width: number, height: number, radius: number) {
  const map = bezelMap(width, height, radius)
  const canvas = document.createElement('canvas')
  canvas.width = map.width
  canvas.height = map.height
  const context = canvas.getContext('2d')
  if (!context) return ''
  context.putImageData(new ImageData(map.data, map.width, map.height), 0, 0)
  return canvas.toDataURL()
}

/** Bends the backdrop of `target` while `enabled` holds, through --glass-refraction. */
export function useLiquidGlass(target: Ref<HTMLElement | undefined>, enabled: () => boolean, strength = 34) {
  const id = `banira-glass-${++serial}`
  let filter: SVGFilterElement | null = null
  let observer: ResizeObserver | null = null
  let frame = 0
  let drawn = ''

  function draw(element: HTMLElement) {
    frame = 0
    const { width, height } = element.getBoundingClientRect()
    if (width < 8 || height < 8) return
    const radius = parseFloat(getComputedStyle(element).borderTopLeftRadius) || 0
    const key = `${Math.round(width)}x${Math.round(height)}r${Math.round(radius)}`
    if (key === drawn) return
    drawn = key
    if (!filter) {
      filter = document.createElementNS(svgNs, 'filter')
      filter.id = id
      filter.setAttribute('color-interpolation-filters', 'sRGB')
      filter.setAttribute('filterUnits', 'userSpaceOnUse')
      filter.setAttribute('primitiveUnits', 'userSpaceOnUse')
      const image = document.createElementNS(svgNs, 'feImage')
      image.setAttribute('result', 'map')
      image.setAttribute('preserveAspectRatio', 'none')
      const displace = document.createElementNS(svgNs, 'feDisplacementMap')
      displace.setAttribute('in', 'SourceGraphic')
      displace.setAttribute('in2', 'map')
      displace.setAttribute('xChannelSelector', 'R')
      displace.setAttribute('yChannelSelector', 'G')
      displace.setAttribute('scale', String(strength))
      filter.append(image, displace)
      filterHost().append(filter)
    }
    for (const node of [filter, filter.firstElementChild!]) {
      node.setAttribute('x', '0')
      node.setAttribute('y', '0')
      node.setAttribute('width', String(Math.round(width)))
      node.setAttribute('height', String(Math.round(height)))
    }
    filter.firstElementChild!.setAttribute('href', mapUrl(width, height, radius))
    element.style.setProperty('--glass-refraction', `url(#${id})`)
    element.dataset.refracting = ''
  }

  function stop(element?: HTMLElement) {
    observer?.disconnect()
    observer = null
    cancelAnimationFrame(frame)
    frame = 0
    drawn = ''
    filter?.remove()
    filter = null
    element?.style.removeProperty('--glass-refraction')
    if (element) delete element.dataset.refracting
  }

  watch([target, enabled], ([element, on], [previous]) => {
    stop(previous ?? element)
    if (!element || !on || !canRefract()) return
    observer = new ResizeObserver(() => { if (!frame) frame = requestAnimationFrame(() => draw(element)) })
    observer.observe(element)
  }, { immediate: true, flush: 'post' })

  onBeforeUnmount(() => stop(target.value))
}
