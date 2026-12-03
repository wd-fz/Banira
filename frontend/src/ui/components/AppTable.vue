<script setup lang="ts" generic="T extends { id: string | null }">
import { computed } from 'vue'
import AppEmpty from './AppEmpty.vue'
import AppPagination from './AppPagination.vue'
import type { ListPage } from '../../app/models'

const props = defineProps<{
  label: string
  headers: { id: string; label: string }[]
  rows: ListPage<T>
  empty?: string
  rowKey?: (row: T) => string
}>()
const emit = defineEmits<{ page: [number] }>()
// Unsubmitted records have no submission ID. Preserve distinct same-name
// records across a refresh with their occurrence within this result page.
const rowKeys = computed(() => {
  const seen = new Map<string, number>()
  return props.rows.items.map(row => {
    if (row.id !== null) return row.id
    const key = props.rowKey?.(row) ?? ''
    const occurrence = seen.get(key) ?? 0
    seen.set(key, occurrence + 1)
    return JSON.stringify([props.rows.page, key, occurrence])
  })
})
</script>

<template>
  <div class="surface-card table-card">
    <div class="table-scroll" tabindex="0" role="region" :aria-label="label">
      <table class="app-table" :aria-label="label">
        <thead v-if="rows.items.length">
          <tr>
            <th v-for="header in headers" :key="header.id" scope="col">{{ header.label }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, index) in rows.items" :key="rowKeys[index]">
            <slot :row="row" />
          </tr>
        </tbody>
      </table>
    </div>
    <AppEmpty v-if="!rows.items.length" :title="empty ?? '暂无记录'" />
    <AppPagination :page="rows.page" :page-size="rows.pageSize" :total="rows.total" @page="emit('page', $event)" />
  </div>
</template>
