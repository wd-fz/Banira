<script setup lang="ts">
import { MSwitch } from '@m3ui-vue/m3ui-vue'
import { ref, useId, watchPostEffect } from 'vue'
import { useUiEngine } from '../engines'
import KonstaScope from '../engines/konsta/KonstaScope.vue'

defineProps<{ label: string; disabled?: boolean }>()
const model = defineModel<boolean>({ required: true })
const engine = useUiEngine()
const id = useId()
const konstaLabel = ref<HTMLElement>()
// Konsta's Toggle draws a plain checkbox; announce it as the switch it looks like.
watchPostEffect(() => konstaLabel.value?.querySelector('input')?.setAttribute('role', 'switch'))
</script>

<template>
  <MSwitch v-if="engine.applied === 'md3e'" v-model="model" :label="label" :disabled="disabled" :icon="false" class="app-switch" />
  <label v-else-if="engine.applied === 'konsta' && engine.konsta" ref="konstaLabel" class="app-switch konsta-switch">
    <span class="ui-switch-label">{{ label }}</span>
    <KonstaScope :is="engine.konsta.KonstaToggle" component="span" :checked="model" :disabled="disabled"
      @change="(event: Event) => model = (event.target as HTMLInputElement).checked" />
  </label>
  <label v-else class="app-switch ui-switch" :for="id">
    <span class="ui-switch-label">{{ label }}</span>
    <input :id="id" v-model="model" type="checkbox" role="switch" :disabled="disabled" />
    <span class="ui-switch-track" aria-hidden="true"><span class="ui-switch-thumb" /></span>
  </label>
</template>
