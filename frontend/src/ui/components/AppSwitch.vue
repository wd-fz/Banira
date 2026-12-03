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
  <label v-else-if="engine.applied === 'konsta' && engine.konsta" class="app-switch switch-row">
    <span>{{ label }}</span>
    <component :is="engine.konsta.KonstaToggle" component="span" :checked="model" :disabled="disabled"
      @change="(event: Event) => model = (event.target as HTMLInputElement).checked" />
  </label>
  <div v-else-if="engine.miuix" class="app-switch switch-row">
    <span :id="id" @click="!disabled && (model = !model)">{{ label }}</span>
    <component :is="engine.miuix.MiuixSwitch" v-model="model" :aria-labelledby="id" :disabled="disabled" />
  </div>
</template>
