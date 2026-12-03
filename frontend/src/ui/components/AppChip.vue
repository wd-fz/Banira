<script setup lang="ts">
import { MChip } from '@m3ui-vue/m3ui-vue'
import { useUiEngine } from '../engines'
import KonstaScope from '../engines/konsta/KonstaScope.vue'

defineProps<{ tone?: string }>()
const engine = useUiEngine()
</script>

<template>
  <MChip v-if="engine.applied === 'md3e'" class="app-chip" :tone="tone"><slot /></MChip>
  <KonstaScope :is="engine.konsta.KonstaChip" v-else-if="engine.applied === 'konsta' && engine.konsta" component="span"
    class="app-chip konsta-chip" :data-tone="tone ?? 'neutral'"><slot /></KonstaScope>
  <span v-else class="app-chip ui-chip" :data-tone="tone ?? 'neutral'"><slot /></span>
</template>
