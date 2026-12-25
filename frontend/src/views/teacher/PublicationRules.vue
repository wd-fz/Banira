<script setup lang="ts">
import { computed, watch } from 'vue'
import { disclosureLabel, retryLabel } from '../../app/format'
import type { SolutionPolicy } from '../../app/models'
import EditorField from './editor/EditorField.vue'

const props = defineProps<{ deadline?: string; lite?: boolean; disabled?: boolean }>()
const policy = defineModel<SolutionPolicy>('policy', { required: true })
const retry = defineModel<boolean>('retry', { required: true })
const options = computed(() => {
  const ids: SolutionPolicy[] = ['question', 'submission']
  if (props.deadline) ids.push('deadline')
  return ids.map(id => ({ id, text: disclosureLabel(id) }))
})
watch(() => props.deadline, value => {
  // Never silently switch from a delayed release to immediate disclosure.
  if (!value && policy.value === 'deadline') policy.value = 'submission'
})
function choose(value: string) {
  const option = options.value.find(item => item.id === value)
  if (option) policy.value = option.id
}
</script>

<template>
  <fieldset :disabled="disabled">
    <legend>作答规则</legend>
    <div class="form-grid">
      <div class="field-note">
        <EditorField :model-value="policy" :options="options" :lite="lite" label="答案公开时机"
          :disabled="disabled" @update:model-value="choose" />
        <p class="app-field-hint">规则发布后锁定。{{ deadline ? '' : '填写截止时间后可选择截止后公开。' }}</p>
      </div>
      <div class="field-note retry-rule">
        <label><input v-model="retry" type="checkbox"> 练习模式 · 答错允许再试一次</label>
        <p class="app-field-hint">{{ retryLabel(retry) }}</p>
      </div>
    </div>
  </fieldset>
</template>
