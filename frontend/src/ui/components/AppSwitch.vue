<script setup lang="ts">
import { MSwitch } from '@m3ui-vue/m3ui-vue'

defineProps<{ label: string; disabled?: boolean }>()
const model = defineModel<boolean>({ required: true })
</script>

<template>
  <MSwitch v-model="model" :label="label" :disabled="disabled" :icon="false" class="app-switch" />
</template>
