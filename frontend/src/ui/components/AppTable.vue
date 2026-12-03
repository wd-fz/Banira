<script setup lang="ts" generic="T extends { id: string | null }">
import { FlexRender, getCoreRowModel, useVueTable } from '@tanstack/vue-table'
import type { ColumnDef } from '@tanstack/vue-table'
import MotionList from '../motion/MotionList.vue'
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
const columns = computed<ColumnDef<T>[]>(() => props.headers.map(header => ({ id: header.id, header: header.label })))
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
const table = useVueTable({
  getRowId: (_row, index) => rowKeys.value[index]!,
  get data() { return props.rows.items },
  get columns() { return columns.value },
  getCoreRowModel: getCoreRowModel(),
  manualPagination: true,
})
</script>

<template>
  <div class="surface-card table-card">
    <div class="table-scroll" tabindex="0" role="region" :aria-label="label">
      <table class="app-table" :aria-label="label">
        <thead v-if="rows.items.length">
          <tr v-for="group in table.getHeaderGroups()" :key="group.id">
            <th v-for="header in group.headers" :key="header.id" scope="col">
              <FlexRender :render="header.column.columnDef.header" :props="header.getContext()" />
            </th>
          </tr>
        </thead>
        <MotionList tag="tbody" :name="label" :keys="rowKeys">
          <tr v-for="row in table.getRowModel().rows" :key="row.id">
            <slot :row="row.original" />
          </tr>
        </MotionList>
      </table>
    </div>
    <AppEmpty v-if="!rows.items.length" :title="empty ?? '暂无记录'" />
    <AppPagination :page="rows.page" :page-size="rows.pageSize" :total="rows.total" @page="emit('page', $event)" />
  </div>
</template>
