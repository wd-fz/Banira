import { inject, shallowRef } from 'vue'
import type { Component, ComputedRef, InjectionKey, ShallowRef } from 'vue'
import type { UiEngine } from '../../app/models'

/**
 * What an engine swaps into the shared components. Anything left out falls back to the
 * MD3E implementation, so an engine only ships the controls whose markup differs.
 */
export interface EngineKit {
  id: UiEngine
  label: string
  Button?: Component
  Chip?: Component
  Switch?: Component
}

export const md3eKit: EngineKit = { id: 'md3e', label: 'Material 3 Expressive' }

export const engineOptions: { value: UiEngine; label: string; description: string }[] = [
  { value: 'md3e', label: 'Material 3 Expressive', description: '圆润形状、色调层次与弹性动效' },
  { value: 'konsta', label: 'iOS 液态玻璃', description: 'Konsta UI 控件、玻璃材质与 iOS 弹簧动效' },
]

const loaders: Record<UiEngine, () => Promise<EngineKit>> = {
  md3e: async () => md3eKit,
  konsta: () => import('./konsta/kit').then(module => module.konstaKit),
}

const loading = new Map<UiEngine, Promise<EngineKit>>()

/** Loads an engine's script and stylesheet once. A failed load can be retried. */
export function loadEngine(id: UiEngine): Promise<EngineKit> {
  let pending = loading.get(id)
  if (!pending) {
    pending = loaders[id]()
    pending.catch(() => loading.delete(id))
    loading.set(id, pending)
  }
  return pending
}

export const engineKey: InjectionKey<ShallowRef<EngineKit>> = Symbol('banira-engine')

export function useEngine(): ShallowRef<EngineKit> {
  return inject(engineKey, shallowRef(md3eKit))
}

/** The resolved colour mode ('system' already applied), for engines whose controls need it in script. */
export const colorModeKey: InjectionKey<ComputedRef<'light' | 'dark'>> = Symbol('banira-color-mode')
