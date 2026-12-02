<script setup lang="ts">
defineProps<{ value: number; max: number; label: string }>()
</script>

<template>
  <progress class="app-progress" :aria-label="label" :value="value" :max="Math.max(1, max)">{{ value }} / {{ max }}</progress>
</template>
