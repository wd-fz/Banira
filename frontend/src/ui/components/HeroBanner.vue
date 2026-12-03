<script setup lang="ts">
import study from '../../assets/study.webp'

defineProps<{ title: string; description?: string }>()
</script>

<template>
  <section class="hero" aria-labelledby="page-title">
    <div class="hero-copy">
      <h1 id="page-title" tabindex="-1">{{ title }}</h1>
      <p v-if="description">{{ description }}</p>
      <slot />
    </div>
    <img :src="study" alt="" class="hero-art" width="860" height="646" />
  </section>
</template>
