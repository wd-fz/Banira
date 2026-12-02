<script setup lang="ts">
import { Preloader } from 'konsta/vue'
import { RouterLink } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'

const props = withDefaults(defineProps<{
  variant?: 'filled' | 'tonal' | 'outlined' | 'text'
  size?: 'xs' | 'sm' | 'md'
  shape?: 'rounded' | 'squared'
  type?: 'button' | 'submit' | 'reset'
  color?: 'primary' | 'error'
  disabled?: boolean
  loading?: boolean
  to?: RouteLocationRaw
}>(), { variant: 'filled', size: 'sm', type: 'button', color: 'primary' })
</script>

<template>
  <RouterLink
    v-if="props.to && !props.disabled"
    :to="props.to"
    class="app-button ios-button"
    :data-variant="props.variant"
    :data-size="props.size"
    :data-color="props.color"
  ><slot /></RouterLink>
  <button
    v-else
    class="app-button ios-button"
    :type="props.type"
    :disabled="props.disabled || props.loading"
    :aria-busy="props.loading || undefined"
    :data-variant="props.variant"
    :data-size="props.size"
    :data-color="props.color"
    :data-loading="props.loading || undefined"
  >
    <Preloader v-if="props.loading" class="ios-button-spinner" aria-hidden="true" />
    <slot />
  </button>
</template>
