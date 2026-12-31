<script setup lang="ts">
import StyledCheckField from './StyledCheckField.vue'
import { Users } from '@lucide/vue'
import { computed, ref } from 'vue'
import type { Option } from '../../app/models'
import { classSelection } from '../../app/publications'
import { useUiEngine } from '../engines'
import AppButton from './AppButton.vue'
import AppDialog from './AppDialog.vue'

const props = withDefaults(defineProps<{ classes: Option[]; disabled: boolean; label?: string }>(), { label: '目标班级' })
const selected = defineModel<string[]>({ required: true })
const engine = useUiEngine()
const state = computed(() => classSelection(props.classes, selected.value))
const summary = computed(() => {
  const { names, count, all } = state.value
  if (!count) return '请选择至少一个班级'
  if (all) return `已选全部 ${count} 个班级`
  return count > 3 ? `${names.slice(0, 2).join('、')}等 ${count} 个班级` : names.join('、')
})
const open = ref(false)
const draft = ref<string[]>([])
const staged = computed(() => classSelection(props.classes, draft.value))
const choices = computed(() => [
  { id: '', text: '全选班级', checked: staged.value.all, partial: staged.value.partial },
  ...props.classes.map(item => ({ ...item, checked: staged.value.has(item.id), partial: false })),
])

function toggle(id: string, current: string[], checked: boolean) {
  return checked ? [...current, id] : current.filter(value => value !== id)
}
function choose() {
  draft.value = [...selected.value]
  open.value = true
}
function apply() {
  selected.value = draft.value
  open.value = false
}
</script>

<template>
  <p v-if="!classes.length" class="muted">暂无可发布的班级。</p>
  <fieldset v-else-if="engine.applied === 'md3e'" class="md-targets" :disabled="disabled">
    <legend>{{ label }}</legend>
    <StyledCheckField class="md-all" :model-value="state.all" :indeterminate="state.partial" :disabled="disabled"
      @update:model-value="selected = state.toggleAll()">
      全选班级 <span aria-hidden="true">（{{ state.count }}/{{ classes.length }}）</span>
    </StyledCheckField>
    <div class="md-class-grid">
      <StyledCheckField v-for="item in classes" :key="item.id" :value="item.id" :model-value="state.has(item.id)"
        :disabled="disabled" @update:model-value="selected = toggle(item.id, selected, $event)">{{ item.text }}</StyledCheckField>
    </div>
  </fieldset>
  <template v-else-if="engine.miuix">
    <component :is="engine.miuix.MiuixArrowPreference" class="mx-targets" :title="'选择' + label"
      aria-haspopup="dialog" :summary="summary"
      :disabled="disabled" :hold-down="open" @click="choose">
      <template #start><Users :size="21" aria-hidden="true" /></template>
      <template #end>{{ state.count }} / {{ classes.length }}</template>
    </component>
    <AppDialog :open="open" :title="'选择' + label" presentation="sheet" @close="open = false">
      <div class="mx-class-list" role="group" :aria-label="label">
        <StyledCheckField v-for="item in choices" :key="item.id" :model-value="item.checked"
          :indeterminate="item.partial" :disabled="disabled"
          @update:model-value="draft = item.id ? toggle(item.id, draft, $event) : staged.toggleAll()">
          {{ item.text }}
        </StyledCheckField>
      </div>
      <div class="dialog-actions">
        <AppButton variant="tonal" @click="open = false">取消</AppButton>
        <AppButton :disabled="disabled" @click="apply">完成（{{ staged.count }}）</AppButton>
      </div>
    </AppDialog>
  </template>
</template>

<style scoped>
.md-class-grid { display: grid; gap: 5px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 10rem), 1fr)); }
.md-all, .md-class-grid label { min-width: 0; overflow-wrap: anywhere; }
.md-class-grid label { padding: .25rem .75rem .25rem .35rem; border-radius: 16px; background: var(--app-paper); }
.md-class-grid label:has(:checked) { background: var(--app-primary-container); }
.mx-targets { background: var(--app-paper); border-radius: var(--app-radius-card); }
.mx-targets :deep(.m-basic-component__end) { white-space: nowrap; }
.mx-class-list { max-height: min(56dvh, 32rem); overflow-y: auto; overscroll-behavior: contain; }
.mx-class-list > label + label { border-top: 1px solid var(--app-border); }
.mx-class-list > label:has(:checked) { font-weight: 600; color: var(--app-primary); }
</style>
