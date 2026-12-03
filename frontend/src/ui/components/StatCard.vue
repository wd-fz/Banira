<script setup lang="ts">
import { ref } from 'vue'
import type { Component } from 'vue'

defineProps<{ label: string; value: number | string | null; icon?: Component; tone?: 'violet' | 'mint' | 'gold' | 'blue'; detail?: string; explanation?: string }>()
const flipped = ref(false)
</script>

<template>
  <component :is="explanation ? 'button' : 'div'" class="stat-wrap" :class="{ 'stat-flip': explanation }"
    :type="explanation ? 'button' : undefined" :aria-pressed="explanation ? flipped : undefined"
    :aria-label="explanation ? (flipped ? label + '，' + explanation + '返回数字' : label + '，' + (value ?? '暂无数据') + '，查看说明') : undefined"
    @click="explanation && (flipped = !flipped)">
    <span class="stat-face stat-front" :aria-hidden="explanation ? flipped : undefined">
      <span class="stat-card" :data-tone="tone || 'violet'">
        <span v-if="icon" class="stat-icon"><component :is="icon" :size="23" aria-hidden="true" /></span>
        <span class="stat-value" :class="{ 'no-value': value === null }">{{ value ?? '暂无数据' }}</span>
        <span class="stat-label">{{ label }}</span>
        <span v-if="detail" class="stat-detail">{{ detail }}</span>
      </span>
    </span>
    <span v-if="explanation" class="stat-face stat-back" :aria-hidden="!flipped">
      <span class="stat-card" :data-tone="tone || 'violet'"><strong>{{ label }}</strong><span>{{ explanation }}</span></span>
    </span>
  </component>
</template>

<style scoped>
.stat-wrap, .stat-face { display: grid; min-width: 0; }
.stat-flip { perspective: 800px; text-align: start; border-radius: 20px; color: inherit; }
.stat-face { grid-area: 1 / 1; }
.stat-flip .stat-face { backface-visibility: hidden; }
.stat-back { transform: rotateY(180deg); }
.stat-flip[aria-pressed="true"] .stat-front { transform: rotateY(-180deg); }
.stat-flip[aria-pressed="true"] .stat-back { transform: rotateY(0); }
.stat-back .stat-card { align-content: center; gap: .25rem; font-size: .84rem; line-height: 1.38; }
.stat-back strong { color: var(--app-primary); }
.banira[data-motion="full"] .stat-flip .stat-face { transition: transform var(--spatial-default-component) var(--spatial-default); }
.banira[data-motion="reduced"] .stat-flip .stat-face { transform: none; transition: opacity 100ms ease-out !important; }
.banira[data-motion="reduced"] .stat-face[aria-hidden="true"] { opacity: 0; }
</style>
