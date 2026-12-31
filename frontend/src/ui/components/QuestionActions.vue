<script setup lang="ts">
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { computed } from 'vue'
import { useUiEngine } from '../engines'
import AppButton from './AppButton.vue'

const props = defineProps<{
  current: number
  last: boolean
  pending: boolean
  handIn: boolean
  submitDisabled: boolean
  confirm?: string
  canConfirm?: boolean
}>()
const emit = defineEmits<{ select: [index: number]; submit: []; confirm: [] }>()
const engine = useUiEngine()
const canSubmit = computed(() => !props.pending && !props.submitDisabled)
</script>

<template>
  <template v-if="engine.applied === 'md3e'">
    <AppButton variant="outlined" :disabled="current === 0 || pending" @click="emit('select', current - 1)">上一题</AppButton>
    <AppButton v-if="confirm" variant="tonal" :disabled="!canSubmit || !canConfirm" @click="emit('confirm')">{{ confirm }}</AppButton>
    <AppButton v-if="handIn" :disabled="!canSubmit" @click="emit('submit')">检查并提交</AppButton>
    <AppButton v-else :disabled="last || pending" @click="emit('select', current + 1)">下一题</AppButton>
  </template>
  <template v-else-if="engine.miuix">
    <component :is="engine.miuix.MiuixIconButton" aria-label="上一题" title="上一题"
      :disabled="current === 0 || pending" @click="emit('select', current - 1)">
      <ChevronLeft aria-hidden="true" />
    </component>
    <AppButton v-if="confirm" :disabled="!canSubmit || !canConfirm" @click="emit('confirm')">{{ confirm }}</AppButton>
    <AppButton v-if="handIn" :variant="confirm ? 'tonal' : 'filled'" :disabled="!canSubmit" @click="emit('submit')">检查并提交</AppButton>
    <component :is="engine.miuix.MiuixIconButton" v-else-if="confirm" aria-label="下一题" title="下一题"
      :disabled="last || pending" @click="emit('select', current + 1)">
      <ChevronRight aria-hidden="true" />
    </component>
    <AppButton v-else :disabled="last || pending" @click="emit('select', current + 1)">下一题</AppButton>
  </template>
</template>
