import { shallowReactive } from 'vue'

type Glass = typeof import('@liquidui/vue')['Glass']

export const liquid = shallowReactive({
  wanted: false,
  glass: undefined as Glass | undefined,
  loading: false,
  error: '',
})

let component: Glass | undefined
let pending: Promise<void> | undefined

/** Keep frost active until the optional LiquidUI bundle is available. */
export function useLiquidGlass(on: boolean) {
  liquid.wanted = on
  liquid.glass = on ? component : undefined
  if (!on || component || pending) return pending

  liquid.error = ''
  liquid.loading = true
  pending = import('@liquidui/vue').then(({ Glass }) => {
    component = Glass
    if (liquid.wanted) liquid.glass = Glass
  }).catch(() => {
    liquid.error = 'Liquid Glass 资源加载失败，已保留毛玻璃。请检查网络后重试。'
  }).finally(() => {
    liquid.loading = false
    pending = undefined
  })
  return pending
}
