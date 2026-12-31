<script setup lang="ts" generic="T extends { id: string | null }">
import type { ListPage } from '../../../app/models'
import AppEmpty from '../../components/AppEmpty.vue'
import AppPagination from '../../components/AppPagination.vue'
import { useMiuix } from '..'

defineProps<{ rows: ListPage<T>; label: string; keys: string[]; empty: string }>()
const emit = defineEmits<{ page: [page: number] }>()
const { MiuixCard } = useMiuix()
</script>

<template>
  <div class="mx-records">
    <MiuixCard v-if="rows.items.length">
      <ul :aria-label="label">
        <li v-for="(item, i) in rows.items" :key="keys[i]"><slot :row="item" /></li>
      </ul>
    </MiuixCard>
    <AppEmpty v-else :title="empty" />
    <AppPagination :page="rows.page" :total="rows.total" :page-size="rows.pageSize" @page="emit('page', $event)" />
  </div>
</template>

<style scoped>
.mx-records { min-width: 0; --m-radius-md: 20px; }
.mx-records ul { list-style: none; margin: 0; padding: 0; }
.mx-records li { position: relative; overflow-wrap: anywhere; }
.mx-records li + li::before { content: ''; height: 1px; background: var(--app-border); position: absolute; inset: 0 20px auto; }
</style>
