<script setup lang="ts">
// Draws one Konsta component inside Konsta's own Provider, so it takes the iOS theme in
// Banira's light or dark mode. The Provider renders no element, so the attributes and slots
// given here go straight to the component. The `k-ios`/`dark` classes on .banira carry the
// matching Tailwind variants.
import { inject, ref } from 'vue'
import type { Component } from 'vue'
import { colorModeKey, useUiEngine } from '..'

defineOptions({ inheritAttrs: false })
defineProps<{ is: Component }>()
const engine = useUiEngine()
const mode = inject(colorModeKey, ref('light'))
</script>

<template>
  <component :is="engine.konsta!.KonstaProvider" theme="ios" :dark="mode === 'dark'" :auto-theme-detection="false">
    <component :is="is" v-bind="$attrs">
      <template v-for="(_, name) in $slots" #[name]><slot :name="name" /></template>
    </component>
  </component>
</template>
