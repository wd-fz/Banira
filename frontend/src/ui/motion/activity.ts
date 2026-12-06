// Multiple independent surfaces may be moving at the same time.
const active = new Map<HTMLElement, number>()
const surfaces = new Map<Element, number>()

export function beginMotion(surface: Element) {
  const root = surface.closest<HTMLElement>('.banira')
  if (!root) return () => {}
  active.set(root, (active.get(root) ?? 0) + 1)
  if (!root.hasAttribute('data-transitioning')) root.setAttribute('data-transitioning', '')
  surfaces.set(surface, (surfaces.get(surface) ?? 0) + 1)
  surface.setAttribute('data-moving', '')
  let released = false
  return () => {
    if (released) return
    released = true
    const remaining = (surfaces.get(surface) ?? 1) - 1
    if (remaining) surfaces.set(surface, remaining)
    else { surfaces.delete(surface); surface.removeAttribute('data-moving') }
    const count = (active.get(root) ?? 1) - 1
    if (count) active.set(root, count)
    else { active.delete(root); root.removeAttribute('data-transitioning') }
  }
}

export function retireLayer(element: HTMLElement) {
  if (document.activeElement instanceof HTMLElement && element.contains(document.activeElement)) document.activeElement.blur()
  element.inert = true
  element.setAttribute('aria-hidden', 'true')
  element.removeAttribute('id')
  for (const child of element.querySelectorAll('[id]')) child.removeAttribute('id')
}
