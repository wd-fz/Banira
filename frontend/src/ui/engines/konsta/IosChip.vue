<script setup lang="ts">
defineProps<{ tone?: string }>()
</script>

<template>
  <span class="app-chip ios-chip" :data-tone="tone || 'neutral'"><slot /></span>
</template>
