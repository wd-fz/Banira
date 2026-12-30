<script setup lang="ts">
import { MButton } from '@m3ui-vue/m3ui-vue'
import { LoaderCircle } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink, useLink } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'
import { useUiEngine } from '../engines'

defineOptions({ inheritAttrs: false })
const props = withDefaults(defineProps<{
  variant?: 'filled' | 'tonal' | 'outlined' | 'text'
  size?: 'xs' | 'sm' | 'md'
  shape?: 'rounded' | 'squared'
  type?: 'button' | 'submit' | 'reset'
  color?: 'primary' | 'error'
  disabled?: boolean
  loading?: boolean
  to?: RouteLocationRaw
}>(), { variant: 'filled', size: 'sm', type: 'button' })
const engine = useUiEngine()
const linked = computed(() => Boolean(props.to && !props.disabled && !props.loading))
const { href, navigate, isActive, isExactActive } = useLink({ to: computed(() => props.to ?? '/') })
</script>

<template>
  <!-- M3UI 2.2.1 passes href=undefined to its RouterLink. Use its native anchor
       branch and keep route resolution and navigation in this adapter. Its own
       spinner is a status region that reads “Loading”, so the shared one is drawn. -->
  <MButton
    v-if="engine.applied === 'md3e'"
    class="app-button"
    :variant="variant"
    :data-variant="variant"
    :size="size"
    :shape="shape"
    :type="type"
    :color="color"
    :disabled="disabled || loading"
    :class="{ 'router-link-active': linked && isActive, 'router-link-exact-active': linked && isExactActive }"
    :href="linked ? href : undefined"
    :aria-current="linked && isExactActive ? 'page' : undefined"
    :aria-busy="loading || undefined"
    v-bind="$attrs"
    @click="linked && navigate($event)"
  >
    <LoaderCircle v-if="loading" class="ui-button-spinner" :size="17" aria-hidden="true" /><slot />
  </MButton>
  <component
    :is="engine.miuix.MiuixButton"
    v-else-if="engine.applied === 'miuix' && engine.miuix && !to && type === 'button' && (variant === 'filled' || variant === 'tonal')"
    class="app-button miuix-button"
    :type="variant === 'filled' ? 'primary' : 'default'"
    :disabled="disabled || loading"
    :data-size="size"
    :data-color="color"
    :aria-busy="loading || undefined"
    v-bind="$attrs"
  >
    <LoaderCircle v-if="loading" class="ui-button-spinner" :size="17" aria-hidden="true" /><slot />
  </component>
  <RouterLink
    v-else-if="to && linked"
    :to="to"
    class="app-button ui-button"
    :data-variant="variant"
    :data-size="size"
    :data-color="color"
    v-bind="$attrs"
  ><slot /></RouterLink>
  <button
    v-else
    class="app-button ui-button"
    :type="type"
    :disabled="disabled || loading"
    :data-variant="variant"
    :data-size="size"
    :data-color="color"
    :aria-busy="loading || undefined"
    v-bind="$attrs"
  >
    <LoaderCircle v-if="loading" class="ui-button-spinner" :size="17" aria-hidden="true" /><slot />
  </button>
</template>
