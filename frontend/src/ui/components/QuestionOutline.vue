<script setup lang="ts">
import { MCard } from '@m3ui-vue/m3ui-vue'
import { Check, ListOrdered } from '@lucide/vue'
import { computed, ref } from 'vue'
import { questionTypes } from '../../app/format'
import type { AuthorQuestion } from '../../app/homeworkEditor'
import { useUiEngine } from '../engines'
import AppButton from './AppButton.vue'
import AppDialog from './AppDialog.vue'

const props = defineProps<{ questions: AuthorQuestion[]; active?: string; disabled: boolean }>()
const emit = defineEmits<{ select: [id: string]; move: [id: string, index: number] }>()
const engine = useUiEngine()
const moving = ref<string>()
const open = ref(false)
const entries = computed(() => props.questions.map((question, index) => ({
  id: question.id,
  label: `${index + 1}. ${question.content?.trim().slice(0, 26) || questionTypes[question.type]}`,
  type: questionTypes[question.type],
})))
const current = computed(() => entries.value.find(item => item.id === props.active))

function drop(index: number) {
  if (moving.value && !props.disabled) emit('move', moving.value, index)
  moving.value = undefined
}
function choose(id: string) {
  open.value = false
  emit('select', id)
}
</script>

<template>
  <section v-if="engine.applied === 'md3e'" class="md-outline" aria-label="题目导航">
    <MCard class="md-outline-card" variant="filled" shape="large" container-color="surface-container-low">
      <h2>题目</h2>
      <ol class="question-index">
        <li v-for="(item, index) in entries" :key="item.id" :draggable="!disabled" @dragstart="moving = item.id"
          @dragover.prevent @drop.prevent="drop(index)" @dragend="moving = undefined">
          <AppButton :variant="item.id === active ? 'tonal' : 'text'" :aria-current="item.id === active ? 'step' : undefined"
            @click="choose(item.id)"><span>{{ item.label }}</span></AppButton>
        </li>
      </ol>
      <slot />
    </MCard>
  </section>
  <section v-else-if="engine.miuix" class="mx-outline" aria-label="题目导航">
    <component :is="engine.miuix.MiuixCard">
      <component :is="engine.miuix.MiuixArrowPreference" :title="`题目目录（${entries.length}）`"
        :summary="current?.label || '先添加一道题'" :disabled="!entries.length" aria-haspopup="dialog"
        :hold-down="open" @click="open = true">
        <template #start><ListOrdered :size="24" aria-hidden="true" /></template>
      </component>
    </component>
    <slot />
    <AppDialog :open="open" title="题目目录" presentation="sheet" @close="open = false">
      <ol class="question-index">
        <li v-for="(item, index) in entries" :key="item.id" :draggable="!disabled" @dragstart="moving = item.id"
          @dragover.prevent @drop.prevent="drop(index)" @dragend="moving = undefined">
          <component :is="engine.miuix.MiuixBasicComponent" clickable :title="item.label" :summary="item.type"
            :aria-current="item.id === active ? 'step' : undefined" @click="choose(item.id)">
            <template v-if="item.id === active" #end><Check aria-hidden="true" :size="19" /></template>
          </component>
        </li>
      </ol>
    </AppDialog>
  </section>
</template>

<style scoped>
.md-outline-card { display: grid; grid-template-columns: minmax(0, 1fr); gap: 1rem; padding: 1rem; }
.md-outline-card h2 { font-size: 1.12rem; font-weight: 700; }
.question-index { margin: 0; list-style: none; padding: 0; }
.md-outline .question-index { display: grid; grid-template-columns: minmax(0, 1fr); gap: .2rem; max-height: 48dvh; overflow-y: auto; padding: 3px; }
.md-outline .app-button { width: 100%; min-height: 44px; justify-content: start; padding-inline: .65rem; }
.md-outline .app-button span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mx-outline { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: .65rem; align-items: center; }
.mx-outline .question-index { max-height: 58dvh; overflow-y: auto; }
.mx-outline li + li { border-top: 1px solid var(--app-border); }
.mx-outline [aria-current] { color: var(--app-primary); background: var(--app-surface-container); }
@media (max-width: 700px) {
  .mx-outline { grid-template-columns: minmax(0, 1fr); }
  .md-outline .question-index { max-height: 26dvh; }
}
</style>
