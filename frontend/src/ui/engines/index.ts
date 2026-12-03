import { defineStore } from 'pinia'
import { ref, shallowRef } from 'vue'
import type { InjectionKey, Ref } from 'vue'
import { engines } from '../../app/interfaceMode'
import type { UiEngine } from '../../app/models'
import konstaStyles from './konsta/konsta.css?url'
import konstaLibraryStyles from './konsta/library.css?url'
import miuixStyles from './miuix/miuix.css?url'
import miuixLibraryStyles from 'miuix-vue/style.css?url'

type StyledEngine = Exclude<UiEngine, 'html'>
export { engines }

/** The light or dark mode the page is painted in, for libraries that need it passed in (Konsta). */
export const colorModeKey: InjectionKey<Readonly<Ref<'light' | 'dark'>>> = Symbol('Banira color mode')

export const engineInfo = (engine: UiEngine) => engines.find(item => item.value === engine) ?? engines[0]!

const timeoutMs = 15_000

// A stylesheet is shared by concurrent switches. A failure removes the link so the next switch can retry.
function stylesheet(engine: StyledEngine, href: string) {
  let loaded: Promise<void> | undefined
  return () => loaded ??= new Promise<void>((resolve, reject) => {
    const link = document.createElement('link')
    link.rel = 'stylesheet'
    link.href = href
    link.dataset.baniraEngine = engine
    const fail = () => { clearTimeout(timer); link.remove(); reject(new Error('stylesheet')) }
    const timer = setTimeout(fail, timeoutMs)
    link.onload = () => { clearTimeout(timer); resolve() }
    link.onerror = fail
    document.head.append(link)
  }).catch(error => {
    loaded = undefined
    throw error
  })
}

const loadMiuixStyle = stylesheet('miuix', miuixStyles)
const loadMiuixLibraryStyle = stylesheet('miuix', miuixLibraryStyles)
const loadKonstaStyle = stylesheet('konsta', konstaStyles)
const loadKonstaLibraryStyle = stylesheet('konsta', konstaLibraryStyles)

type Transition = (apply: () => void) => void

/**
 * The engine the page is drawn with. A requested engine is applied only once its
 * styles have loaded; if they fail, the current engine stays and `error` says why.
 */
export const useUiEngine = defineStore('ui-engine', () => {
  const applied = ref<StyledEngine>('md3e')
  const loading = ref<StyledEngine | null>(null)
  const error = ref('')
  const failed = ref<StyledEngine | null>(null)
  const loaded = new Set<StyledEngine>(['md3e'])
  const miuix = shallowRef<typeof import('./miuix/components')>()
  const konsta = shallowRef<typeof import('./konsta/components')>()
  const transition = shallowRef<Transition>(apply => apply())
  let request = 0

  async function load(engine: StyledEngine) {
    if (engine === 'konsta') {
      const [components] = await Promise.all([import('./konsta/components'), loadKonstaLibraryStyle(), loadKonstaStyle()])
      konsta.value = components
    }
    if (engine === 'miuix') {
      const [components] = await Promise.all([import('./miuix/components'), loadMiuixStyle(), loadMiuixLibraryStyle()])
      miuix.value = components
    }
  }

  async function use(engine: StyledEngine) {
    const ticket = ++request
    if (engine === applied.value && !loading.value) {
      error.value = ''
      failed.value = null
      return true
    }
    if (!loaded.has(engine)) {
      loading.value = engine
      try {
        await load(engine)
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

  return { applied, loading, error, failed, miuix, konsta, use, dismiss, transition }
})
