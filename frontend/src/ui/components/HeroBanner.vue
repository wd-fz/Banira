<script setup lang="ts">
import study from '../../assets/study.webp'
import { useUiEngine } from '../engines'

defineProps<{ title: string; description?: string }>()
const engine = useUiEngine()
</script>

<template>
  <section class="hero" aria-labelledby="page-title">
    <div class="hero-copy">
      <h1 id="page-title" tabindex="-1">{{ title }}</h1>
      <div class="hero-summary">
        <p v-if="description">{{ description }}</p>
        <slot />
      </div>
    </div>
    <img v-if="engine.applied !== 'miuix'" :src="study" alt="" class="hero-art" width="860" height="646" />
  </section>
</template>
