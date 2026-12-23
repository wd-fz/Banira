<script setup lang="ts">
import type { TeacherDraft } from '../../../app/homeworkEditor'
import EditorWorkspace from './EditorWorkspace.vue'

defineProps<{ model: TeacherDraft }>()
</script>

<template>
  <EditorWorkspace :key="model.id" :model="model" />
</template>

<style>
.homework-editor-grid { display: grid; grid-template-columns: minmax(11rem, 1fr) minmax(0, 2.6fr) minmax(14rem, 1.4fr); gap: 1rem; align-items: start; }
.homework-editor-grid .question-index { grid-template-columns: minmax(0, 1fr); gap: 2px; margin: 0; }
.homework-editor-grid .question-index button {
  width: 100%; min-height: 44px; padding: .4rem .75rem; overflow: hidden; border-radius: var(--app-radius-row);
  color: var(--app-on-surface); text-align: start; text-overflow: ellipsis; white-space: nowrap;
}
.homework-editor-grid .question-index button:hover { background: var(--app-surface-container); }
.homework-editor-grid .question-index button[aria-current="step"] { background: var(--app-primary-container); color: var(--app-on-primary-container); font-weight: 680; }
@media (min-width: 1051px) {
  .homework-editor-grid > :is(section:first-child, aside) { position: sticky; top: 72px; max-height: calc(100dvh - 88px); overflow-y: auto; }
}
@media (max-width: 1050px) {
  .homework-editor-grid { grid-template-columns: minmax(10rem, 1fr) minmax(0, 2.5fr); }
  .homework-editor-grid aside { grid-column: 2; }
}
@media (max-width: 700px) {
  .homework-editor-grid { grid-template-columns: minmax(0, 1fr); }
  .homework-editor-grid aside { grid-column: auto; }
}
</style>
