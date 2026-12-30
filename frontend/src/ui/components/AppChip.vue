<script setup lang="ts">
import { MChip } from '@m3ui-vue/m3ui-vue'
import { useUiEngine } from '../engines'

defineProps<{ tone?: string }>()
const engine = useUiEngine()
</script>

<template>
  <MChip v-if="engine.applied === 'md3e'" class="app-chip" :tone="tone"><slot /></MChip>
  <span v-else class="app-chip ui-chip" :data-tone="tone ?? 'neutral'"><slot /></span>
</template>
