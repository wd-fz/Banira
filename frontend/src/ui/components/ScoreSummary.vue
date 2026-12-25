<script setup lang="ts">
import { formatScore } from '../../app/format'
import type { Score } from '../../app/models'
import StatCard from './StatCard.vue'

defineProps<{ score: Score }>()
</script>

<template>
  <div class="stat-grid">
    <StatCard label="客观题得分" :value="`${formatScore(score.objectiveScoreUnits)} / ${formatScore(score.objectiveMaxUnits)}`" />
    <StatCard label="最终成绩" :value="score.totalScoreUnits == null ? '待批改' : `${formatScore(score.totalScoreUnits)} / ${formatScore(score.maxScoreUnits)}`"
      :detail="score.totalScoreUnits == null ? `作业满分 ${formatScore(score.maxScoreUnits)} 分` : undefined" />
  </div>
</template>
