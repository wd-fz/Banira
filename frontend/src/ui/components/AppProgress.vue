<script setup lang="ts">
import { MProgressBar } from '@m3ui-vue/m3ui-vue'
import { computed } from 'vue'
import { useUiEngine } from '../engines'

const props = defineProps<{ value: number; max: number; label: string }>()
const engine = useUiEngine()
const maximum = computed(() => Math.max(1, props.max))
const completed = computed(() => Math.min(maximum.value, Math.max(0, props.value)))
const fraction = computed(() => completed.value / maximum.value)
</script>

<template>
  <div role="progressbar" :aria-label="label" :aria-valuemin="0" :aria-valuenow="completed" :aria-valuemax="maximum">
    <MProgressBar v-if="engine.applied === 'md3e'" :value="fraction * 100" :thickness="8"
      color="var(--app-primary)" track-color="var(--app-primary-container)" aria-hidden="true" />
    <component :is="engine.miuix.MiuixProgressIndicator" v-else-if="engine.applied === 'miuix' && engine.miuix"
      :progress="fraction" :size="8" aria-hidden="true" />
    <component :is="engine.konsta.KonstaProgressbar" v-else-if="engine.konsta" component="div"
      :progress="fraction" aria-hidden="true" />
  </div>
</template>
