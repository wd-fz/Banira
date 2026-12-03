<script setup lang="ts">
import { MPagination } from '@m3ui-vue/m3ui-vue'
import { computed } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { useUiEngine } from '../engines'
import AppButton from './AppButton.vue'

const props = defineProps<{ page: number; pageSize: number; total: number }>()
const emit = defineEmits<{ page: [page: number] }>()
const engine = useUiEngine()
const perPage = computed(() => Math.max(1, props.pageSize))
const last = computed(() => Math.max(1, Math.ceil(props.total / perPage.value)))
const variant = computed(() => engine.applied === 'miuix' ? 'tonal' : 'outlined')
</script>

<template>
  <nav v-if="last > 1" class="app-pagination" aria-label="分页">
    <MPagination v-if="engine.applied === 'md3e'" class="md3-pagination"
      :page="page" :per-page="perPage" :total="total" @update:page="emit('page', $event)" />
    <template v-else>
      <p>第 {{ page }} / {{ last }} 页 · 共 {{ total }} 条</p>
      <div class="button-row">
        <AppButton :variant="variant" :disabled="page <= 1" aria-label="上一页" @click="emit('page', page - 1)">
          <ChevronLeft :size="19" aria-hidden="true" />
        </AppButton>
        <AppButton :variant="variant" :disabled="page >= last" aria-label="下一页" @click="emit('page', page + 1)">
          <ChevronRight :size="19" aria-hidden="true" />
        </AppButton>
      </div>
    </template>
  </nav>
</template>

<style scoped>
.md3-pagination { width: 100%; }
</style>
