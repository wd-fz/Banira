<script setup lang="ts">
import type { Component } from 'vue'

defineProps<{ label: string; value: number | string | null; icon?: Component; tone?: 'violet' | 'mint' | 'gold' | 'blue'; detail?: string }>()
</script>

<template>
  <div class="stat-card" :data-tone="tone || 'violet'">
    <span v-if="icon" class="stat-icon"><component :is="icon" :size="23" aria-hidden="true" /></span>
    <div class="stat-value" :class="{ 'no-value': value === null }">{{ value ?? '暂无数据' }}</div>
    <div class="stat-label">{{ label }}</div>
    <p v-if="detail" class="stat-detail">{{ detail }}</p>
  </div>
</template>
