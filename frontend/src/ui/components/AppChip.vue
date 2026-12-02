<script setup lang="ts">
import { MChip } from '@m3ui-vue/m3ui-vue'
import { useEngine } from '../engines/registry'

defineProps<{ tone?: string }>()
const engine = useEngine()
</script>

<template>
  <component :is="engine.Chip" v-if="engine.Chip" :tone="tone"><slot /></component>
  <MChip v-else class="app-chip" :tone="tone"><slot /></MChip>
</template>
