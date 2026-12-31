<script setup lang="ts">
import type { TeacherDraft } from '../../../app/homeworkEditor'
import EditorWorkspace from './EditorWorkspace.vue'

defineProps<{ model: TeacherDraft }>()
</script>

<template>
  <EditorWorkspace :key="model.id" :model="model" />
</template>

<style>
.homework-editor-grid { display: grid; gap: 1rem; align-items: start; grid-template-columns: minmax(0, 1fr); }
.banira[data-ui-engine="miuix"] .homework-editor-grid { max-width: 62rem; width: 100%; margin-inline: auto; }
@media (min-width: 720px) {
  .banira[data-ui-engine="md3e"] .homework-editor-grid { grid-template-columns: minmax(11rem, 1fr) minmax(0, 2.5fr); }
  .banira[data-ui-engine="md3e"] .homework-editor-grid aside { grid-column: 2; }
  .homework-editor-grid > .md-outline { position: sticky; top: 72px; max-height: calc(100dvh - 88px); overflow-y: auto; }
}
@media (min-width: 1150px) {
  .banira[data-ui-engine="md3e"] .homework-editor-grid {
    grid-template-columns: minmax(11rem, 1fr) minmax(0, 2.6fr) minmax(14rem, 1.4fr);
  }
  .banira[data-ui-engine="md3e"] .homework-editor-grid aside {
    grid-column: 3; position: sticky; top: 72px; max-height: calc(100dvh - 88px); overflow-y: auto;
  }
}
</style>
