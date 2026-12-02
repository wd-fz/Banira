import { defineStore } from 'pinia'
import { ref, shallowRef } from 'vue'
import type { UiEngine } from '../../app/models'
import konstaStyles from './konsta/konsta.css?url'
import miuixStyles from './miuix/miuix.css?url'

export interface EngineInfo {
  value: UiEngine
  label: string
  platform: string
  description: string
}

export const engines: readonly EngineInfo[] = [
  { value: 'md3e', label: 'Material 3 Expressive', platform: 'Android · 默认', description: '饱满色块、大圆角与表现力弹簧' },
  { value: 'miuix', label: 'Miuix', platform: 'HyperOS', description: '平滑圆角、大标题与克制的蓝色强调' },
  { value: 'konsta', label: 'Konsta UI · iOS', platform: 'iOS 26', description: 'Liquid Glass 液态玻璃、分组列表与浮动标签栏' },
]

export const engineInfo = (engine: UiEngine) => engines.find(item => item.value === engine) ?? engines[0]!

const timeoutMs = 15_000

// MD3E ships in the entry bundle; the others are stylesheets fetched the first
// time they're chosen. A sheet that fails is removed, so choosing it again retries.
function stylesheet(engine: UiEngine, href: string) {
  return () => new Promise<void>((resolve, reject) => {
    const link = document.createElement('link')
    link.rel = 'stylesheet'
    link.href = href
    link.dataset.baniraEngine = engine
    const fail = () => { clearTimeout(timer); link.remove(); reject(new Error('stylesheet')) }
    const timer = setTimeout(fail, timeoutMs)
    link.onload = () => { clearTimeout(timer); resolve() }
    link.onerror = fail
    document.head.append(link)
  })
}

const loaders: Record<UiEngine, () => Promise<unknown>> = {
  md3e: () => Promise.resolve(),
  miuix: stylesheet('miuix', miuixStyles),
  konsta: stylesheet('konsta', konstaStyles),
}

type Transition = (apply: () => void) => void

/**
 * The engine the page is drawn with. A requested engine is applied only once its
 * styles have loaded; if they fail, the current engine stays and `error` says why.
 */
export const useUiEngine = defineStore('ui-engine', () => {
  const applied = ref<UiEngine>('md3e')
  const loading = ref<UiEngine | null>(null)
  const error = ref('')
  const failed = ref<UiEngine | null>(null)
  const loaded = new Set<UiEngine>(['md3e'])
  const transition = shallowRef<Transition>(apply => apply())
  let request = 0

  async function use(engine: UiEngine) {
    const ticket = ++request
    if (engine === applied.value && !loading.value) {
      error.value = ''
      failed.value = null
      return true
    }
    if (!loaded.has(engine)) {
      loading.value = engine
      try {
        await loaders[engine]()
        loaded.add(engine)
      } catch {
        if (ticket !== request) return false
        loading.value = null
        failed.value = engine
        error.value = `${engineInfo(engine).label} 的界面资源加载失败，已保留当前界面。请检查网络后重试。`
        return false
      }
    }
    if (ticket !== request) return false
    loading.value = null
    failed.value = null
    error.value = ''
    transition.value(() => { applied.value = engine })
    return true
  }

  function dismiss() {
    error.value = ''
  }

  return { applied, loading, error, failed, use, dismiss, transition }
})
