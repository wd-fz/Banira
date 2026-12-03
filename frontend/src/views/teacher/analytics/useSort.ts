import { computed, ref } from 'vue'
import type { Ref } from 'vue'

/** Column sorting for the dashboard tables; missing values always sort last. */
export function useSort<T>(rows: Ref<T[]>, initial: keyof T & string, direction: 'ascending' | 'descending' = 'ascending') {
  type K = keyof T & string
  const key = ref(initial) as Ref<K>
  const order = ref(direction)
  const sorted = computed(() => {
    const sign = order.value === 'ascending' ? 1 : -1
    return [...rows.value].sort((a, b) => {
      const x = a[key.value]
      const y = b[key.value]
      if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1
      if (typeof x === 'number' && typeof y === 'number') return (x - y) * sign
      return String(x).localeCompare(String(y), 'zh-CN') * sign
    })
  })
  function sortBy(next: K) {
    if (key.value === next) order.value = order.value === 'ascending' ? 'descending' : 'ascending'
    else {
      key.value = next
      order.value = 'ascending'
    }
  }
  const sortState = (column: K) => key.value === column ? order.value : 'none'
  return { sorted, sortBy, sortState }
}
