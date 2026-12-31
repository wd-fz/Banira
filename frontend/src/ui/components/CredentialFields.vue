<script setup lang="ts">
import { useUiEngine } from '../engines'
const engine = useUiEngine()
</script>

<template>
  <component :is="engine.miuix.MiuixCard" v-if="engine.applied === 'miuix' && engine.miuix" class="mx-credentials">
    <slot />
  </component>
  <slot v-else />
</template>

<style scoped>
.mx-credentials { --m-input-color: transparent; }
.mx-credentials :deep(.app-field) {
  grid-template-columns: auto minmax(0, 1fr); align-items: center; gap: .5rem;
  margin-inline: 18px; padding-block: 6px;
}
.mx-credentials :deep(.app-field + .app-field) { border-top: 1px solid var(--app-border); }
.mx-credentials :deep(.app-field-label) { color: var(--app-on-surface); font-size: 1rem; font-weight: 530; }
.mx-credentials :deep(.app-field-hint) { grid-column: 1 / -1; }
.mx-credentials :deep(.app-field .m-input), .mx-credentials :deep(.app-field .app-input-wrap input) { background: transparent; }
.mx-credentials :deep(.app-field .app-input-wrap) { min-width: 0; }
</style>
