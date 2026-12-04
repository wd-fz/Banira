<script setup lang="ts">
import { defineAsyncComponent } from 'vue'

const AppButton = defineAsyncComponent(() => import('../../../ui/components/AppButton.vue'))
defineProps<{ lite?: boolean; disabled?: boolean; primary?: boolean }>()
</script>

<template>
  <button v-if="lite" type="button" :disabled="disabled"><slot /></button>
  <AppButton v-else :disabled="disabled" :variant="primary ? 'filled' : 'outlined'"><slot /></AppButton>
</template>
