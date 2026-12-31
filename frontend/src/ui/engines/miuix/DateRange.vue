<script setup lang="ts">
import { CalendarRange } from '@lucide/vue'
import { computed, ref } from 'vue'
import AppButton from '../../components/AppButton.vue'
import AppDialog from '../../components/AppDialog.vue'
import AppTextField from '../../components/AppTextField.vue'
import { useMiuix } from '..'

const props = defineProps<{ from: string; to: string }>()
const emit = defineEmits<{ apply: [value: { from?: string; to?: string }] }>()
const { MiuixArrowPreference } = useMiuix()
const open = ref(false)
const start = ref('')
const end = ref('')
const range = computed(() => props.from || props.to ? (props.from || '不限') + ' 至 ' + (props.to || '不限') : '不限')
function edit() {
  start.value = props.from
  end.value = props.to
  open.value = true
}
function apply() {
  open.value = false
  emit('apply', { from: start.value || undefined, to: end.value || undefined })
}
</script>

<template>
  <MiuixArrowPreference title="发布日期" aria-label="选择发布日期" :summary="range"
    aria-haspopup="dialog" :hold-down="open" @click="edit">
    <template #start><CalendarRange :size="22" aria-hidden="true" /></template>
  </MiuixArrowPreference>
  <AppDialog title="发布日期" presentation="sheet" :open="open" @close="open = false">
    <form class="an-filters stack" @submit.prevent="apply">
      <div class="date-fields">
        <AppTextField v-model="start" label="发布日期从" type="date" :max="end || undefined" />
        <AppTextField v-model="end" label="到" type="date" :min="start || undefined" />
      </div>
      <div class="dialog-actions">
        <AppButton variant="tonal" @click="start = ''; end = ''">清空日期</AppButton>
        <AppButton type="submit">应用日期</AppButton>
      </div>
    </form>
  </AppDialog>
</template>

<style scoped>
.date-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .7rem; }
@media (max-width: 500px) { .date-fields { grid-template-columns: minmax(0, 1fr); } }
</style>
