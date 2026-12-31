<script setup lang="ts">
import { BookOpenCheck } from '@lucide/vue'
import { computed, ref } from 'vue'
import { disclosureLabel, retryLabel } from '../../app/format'
import type { Option, SolutionPolicy } from '../../app/models'
import { useUiEngine } from '../engines'
import AppDialog from './AppDialog.vue'
import AppOption from './AppOption.vue'
import AppSelect from './AppSelect.vue'
import AppSwitch from './AppSwitch.vue'
import { MCheckbox } from '@m3ui-vue/m3ui-vue'

const props = defineProps<{ options: Option[]; policy: SolutionPolicy; disabled?: boolean }>()
const emit = defineEmits<{ choose: [value: string] }>()
const retry = defineModel<boolean>('retry', { required: true })
const engine = useUiEngine()
const open = ref(false)
const hint = computed(() => '规则发布后锁定。' + (props.options.some(opt => opt.id === 'deadline') ? '' : '填写截止时间后可选择截止后公开。'))
</script>

<template>
  <fieldset v-if="engine.applied === 'md3e'" class="md-rules stack" :disabled="disabled">
    <legend>作答规则</legend>
    <div class="field-note">
      <AppSelect :model-value="policy" label="答案公开时机" :options="options" :disabled="disabled" @update:model-value="emit('choose', $event)" />
      <p class="app-field-hint">{{ hint }}</p>
    </div>
    <MCheckbox v-model="retry" label="练习模式 · 答错允许再试一次" :description="retryLabel(retry)" :disabled="disabled" />
  </fieldset>
  <template v-else-if="engine.miuix">
    <component :is="engine.miuix.MiuixCard" class="mx-rules">
      <component :is="engine.miuix.MiuixArrowPreference" title="答案公开时机" aria-label="答案公开时机"
        :summary="disclosureLabel(policy)" :disabled="disabled" :hold-down="open" aria-haspopup="dialog" @click="open = true">
        <template #start><BookOpenCheck :size="21" aria-hidden="true" /></template>
      </component>
      <AppSwitch v-model="retry" label="练习模式 · 答错允许再试一次" :disabled="disabled" />
      <p class="app-field-hint">{{ retryLabel(retry) }}</p>
    </component>
    <AppDialog :open="open" title="答案公开时机" presentation="sheet" @close="open = false">
      <div>
        <AppOption v-for="item in options" :key="item.id" :label="item.text" :selected="policy === item.id" :disabled="disabled"
          @click="emit('choose', item.id); open = false" />
      </div>
      <p class="app-field-hint">{{ hint }}</p>
    </AppDialog>
  </template>
</template>

<style scoped>
.md-rules legend { margin-bottom: .75rem; }
.md-rules :deep(input[type="checkbox"]) { width: 100%; height: 100%; margin: 0; inset: 0; clip: auto; clip-path: none; opacity: 0; cursor: pointer; }
.mx-rules .switch-row { border-top: 1px solid var(--app-border); padding: .85rem 0 0; margin-inline: 1.25rem; }
.mx-rules .app-field-hint { padding: .1rem 1.25rem 1rem; }
</style>
