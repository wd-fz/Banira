<script setup lang="ts">
defineProps<{ label: string; value: number | string | null; detail?: string }>()
</script>

<template>
  <div class="stat-card">
    <span class="stat-label">{{ label }}</span>
    <span class="stat-value" :class="{ 'no-value': value === null }">{{ value ?? '暂无数据' }}</span>
    <span v-if="detail" class="stat-detail">{{ detail }}</span>
  </div>
</template>
