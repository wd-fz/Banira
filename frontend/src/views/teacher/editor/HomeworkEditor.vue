<script setup lang="ts">
import type { TeacherDraft } from '../../../app/homeworkEditor'
import EditorWorkspace from './EditorWorkspace.vue'

defineProps<{ model: TeacherDraft }>()
</script>

<template>
  <EditorWorkspace :key="model.id" :model="model" />
</template>

<style>
.homework-editor-grid { display: grid; grid-template-columns: minmax(10rem, 1fr) minmax(0, 2.5fr) minmax(13rem, 1.3fr); gap: 1rem; align-items: start; }
.homework-editor-grid ol { padding: 0; }
.homework-editor-grid button[aria-current="step"] { color: var(--app-primary); font-weight: 700; }
.homework-editor-grid legend { margin-bottom: .55rem; }
@media (max-width: 1050px) {
  .homework-editor-grid { grid-template-columns: minmax(10rem, 1fr) minmax(0, 2.5fr); }
  .homework-editor-grid aside { grid-column: 2; }
}
@media (max-width: 700px) {
  .homework-editor-grid { grid-template-columns: minmax(0, 1fr); }
  .homework-editor-grid aside { grid-column: auto; }
}
</style>
