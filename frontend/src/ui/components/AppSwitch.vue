<script setup lang="ts">
import { MSwitch } from '@m3ui-vue/m3ui-vue'
import { useEngine } from '../engines/registry'

defineProps<{ label: string; disabled?: boolean }>()
const model = defineModel<boolean>({ required: true })
const engine = useEngine()
</script>

<template>
  <component :is="engine.Switch" v-if="engine.Switch" v-model="model" :label="label" :disabled="disabled" />
  <MSwitch v-else v-model="model" :label="label" :disabled="disabled" :icon="false" class="app-switch" />
</template>
