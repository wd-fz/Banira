<script lang="ts">
import { defineAsyncComponent } from 'vue'
import { RouterLink, type RouteLocationRaw } from 'vue-router'

const AppButton = defineAsyncComponent(() => import('../../../ui/components/AppButton.vue'))
</script>

<script setup lang="ts">
defineProps<{ lite?: boolean; disabled?: boolean; primary?: boolean; quiet?: boolean; submit?: boolean; to?: RouteLocationRaw }>()
</script>

<template>
  <RouterLink v-if="lite && to" :to="to"><slot /></RouterLink>
  <button v-else-if="lite" :type="submit ? 'submit' : 'button'" :disabled="disabled"><slot /></button>
  <AppButton v-else :to="to" :type="submit ? 'submit' : 'button'" :disabled="disabled" :variant="primary ? 'filled' : quiet ? 'text' : 'outlined'"><slot /></AppButton>
</template>
