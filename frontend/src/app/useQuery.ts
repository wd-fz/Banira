import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { LocationQueryRaw } from 'vue-router'

export function useQuery() {
  const route = useRoute()
  const router = useRouter()

  function field(name: string, fallback = '') {
    return computed(() => typeof route.query[name] === 'string' ? route.query[name] : fallback)
  }

  /** What a filter form edits. It follows the address, so going back also puts the earlier filter back in the form. */
  function draft(name: string) {
    const applied = field(name)
    const value = ref(applied.value)
    watch(applied, next => { value.value = next })
    return value
  }

  function update(change: LocationQueryRaw) {
    return router.push({ query: { ...route.query, page: undefined, ...change } })
  }

  return { field, draft, update, page: (value: number) => update({ page: value > 1 ? value : undefined }) }
}
