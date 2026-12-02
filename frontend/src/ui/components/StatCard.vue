<script setup lang="ts">
import { ref } from 'vue'
import type { Component } from 'vue'
import { useCountUp } from '../motion/useCountUp'

const props = defineProps<{ label: string; value: number | string | null; icon?: Component; tone?: 'violet' | 'mint' | 'gold' | 'blue'; detail?: string }>()
const card = ref<HTMLElement>()
const shown = useCountUp(() => props.value, card)
</script>

<template>
  <div ref="card" class="stat-card" :data-tone="tone || 'violet'">
    <span v-if="icon" class="stat-icon"><component :is="icon" :size="23" aria-hidden="true" /></span>
    <div class="stat-value" :class="{ 'no-value': value === null }">{{ value === null ? '暂无数据' : shown }}</div>
    <div class="stat-label">{{ label }}</div>
    <p v-if="detail" class="stat-detail">{{ detail }}</p>
  </div>
</template>
