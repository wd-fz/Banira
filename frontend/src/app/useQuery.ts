import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { LocationQueryRaw } from 'vue-router'

export function useQuery() {
  const route = useRoute()
  const router = useRouter()

  function field(name: string, fallback = '') {
    return computed(() => typeof route.query[name] === 'string' ? route.query[name] : fallback)
  }

  function update(change: LocationQueryRaw) {
    return router.push({ query: { ...route.query, page: undefined, ...change } })
  }

  return { field, update, page: (value: number) => update({ page: value > 1 ? value : undefined }) }
}
