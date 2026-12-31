<script setup lang="ts">
import { MCard } from '@m3ui-vue/m3ui-vue'
import { useUiEngine } from '../engines'

defineProps<{ label: string; value: number | string | null; detail?: string }>()
const engine = useUiEngine()
</script>

<template>
  <MCard v-if="engine.applied === 'md3e'" variant="filled" shape="large" class="stat-card">
    <span class="stat-label">{{ label }}</span>
    <strong class="stat-value" :class="{ 'no-value': value === null }">{{ value ?? '暂无数据' }}</strong>
    <span v-if="detail" class="stat-detail">{{ detail }}</span>
  </MCard>
  <div v-else-if="engine.miuix" class="stat-card">
    <strong class="stat-value" :class="{ 'no-value': value === null }">{{ value ?? '暂无数据' }}</strong>
    <component :is="engine.miuix.MiuixText" as="span" type="body2" class="stat-label" color="var(--app-muted)">{{ label }}</component>
    <span v-if="detail" class="stat-detail">{{ detail }}</span>
  </div>
</template>
