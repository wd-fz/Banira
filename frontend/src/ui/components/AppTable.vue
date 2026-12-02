<script setup lang="ts" generic="T">
import { FlexRender, getCoreRowModel, useVueTable } from '@tanstack/vue-table'
import type { ColumnDef } from '@tanstack/vue-table'
import { computed } from 'vue'
import AppEmpty from './AppEmpty.vue'
import AppPagination from './AppPagination.vue'
import type { ListPage } from '../../app/models'

const props = defineProps<{
  label: string
  headers: { id: string; label: string }[]
  rows: ListPage<T>
  empty?: string
}>()
const emit = defineEmits<{ page: [number] }>()
const columns = computed<ColumnDef<T>[]>(() => props.headers.map(header => ({ id: header.id, header: header.label })))
const table = useVueTable({
  get data() { return props.rows.items },
  get columns() { return columns.value },
  getCoreRowModel: getCoreRowModel(),
  manualPagination: true,
})
</script>

<template>
  <div class="surface-card table-card">
    <div v-if="rows.items.length" class="table-scroll" tabindex="0" role="region" :aria-label="label">
      <table class="app-table" :aria-label="label">
        <thead>
          <tr v-for="group in table.getHeaderGroups()" :key="group.id">
            <th v-for="header in group.headers" :key="header.id" scope="col">
              <FlexRender :render="header.column.columnDef.header" :props="header.getContext()" />
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in table.getRowModel().rows" :key="row.id">
            <slot :row="row.original" />
          </tr>
        </tbody>
      </table>
    </div>
    <AppEmpty v-else :title="empty ?? '暂无记录'" />
    <AppPagination :page="rows.page" :page-size="rows.pageSize" :total="rows.total" @page="emit('page', $event)" />
  </div>
</template>
