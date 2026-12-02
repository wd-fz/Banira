<script setup lang="ts">
import { MChip } from '@m3ui-vue/m3ui-vue'

defineProps<{ tone?: string }>()
</script>

<template>
  <MChip class="app-chip" :tone="tone"><slot /></MChip>
</template>
