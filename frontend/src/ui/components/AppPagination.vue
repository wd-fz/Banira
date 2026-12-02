<script setup lang="ts">
import { computed } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import AppButton from './AppButton.vue'

const props = defineProps<{ page: number; pageSize: number; total: number }>()
const emit = defineEmits<{ page: [page: number] }>()
const last = computed(() => Math.max(1, Math.ceil(props.total / Math.max(1, props.pageSize))))
</script>

<template>
  <nav v-if="last > 1" class="app-pagination" aria-label="分页">
    <p>第 {{ page }} / {{ last }} 页 · 共 {{ total }} 条</p>
    <div class="button-row">
      <AppButton variant="outlined" :disabled="page <= 1" aria-label="上一页" @click="emit('page', page - 1)">
        <ChevronLeft :size="19" aria-hidden="true" />
      </AppButton>
      <AppButton variant="outlined" :disabled="page >= last" aria-label="下一页" @click="emit('page', page + 1)">
        <ChevronRight :size="19" aria-hidden="true" />
      </AppButton>
    </div>
  </nav>
</template>
