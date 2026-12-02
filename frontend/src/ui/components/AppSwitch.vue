<script setup lang="ts">
import { MSwitch } from '@m3ui-vue/m3ui-vue'
import { useId } from 'vue'
import { useUiEngine } from '../engines'

defineProps<{ label: string; disabled?: boolean }>()
const model = defineModel<boolean>({ required: true })
const engine = useUiEngine()
const id = useId()
</script>

<template>
  <MSwitch v-if="engine.applied === 'md3e'" v-model="model" :label="label" :disabled="disabled" :icon="false" class="app-switch" />
  <label v-else class="app-switch ui-switch" :for="id">
    <span class="ui-switch-label">{{ label }}</span>
    <input :id="id" v-model="model" type="checkbox" role="switch" :disabled="disabled" />
    <span class="ui-switch-track" aria-hidden="true"><span class="ui-switch-thumb" /></span>
  </label>
</template>
