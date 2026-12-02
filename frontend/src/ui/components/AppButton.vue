<script setup lang="ts">
import { MButton } from '@m3ui-vue/m3ui-vue'
import type { RouteLocationRaw } from 'vue-router'

withDefaults(defineProps<{
  variant?: 'filled' | 'tonal' | 'outlined' | 'text'
  size?: 'xs' | 'sm' | 'md'
  shape?: 'rounded' | 'squared'
  type?: 'button' | 'submit' | 'reset'
  color?: 'primary' | 'error'
  disabled?: boolean
  loading?: boolean
  to?: RouteLocationRaw
}>(), { size: 'sm', type: 'button' })
</script>

<template>
  <MButton
    class="app-button"
    :variant="variant"
    :size="size"
    :shape="shape"
    :type="type"
    :color="color"
    :disabled="disabled"
    :loading="loading"
    :to="to"
    :aria-busy="loading || undefined"
  >
    <slot />
  </MButton>
</template>
