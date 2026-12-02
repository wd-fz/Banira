<script setup lang="ts">
import { Calculator, Medal } from '@lucide/vue'
import { formatScore } from '../../app/format'
import type { Score } from '../../app/models'
import StatCard from './StatCard.vue'

defineProps<{ score: Score }>()
</script>

<template>
  <div class="score-summary">
    <StatCard label="客观题得分" :value="`${formatScore(score.objectiveScoreUnits)} / ${formatScore(score.objectiveMaxUnits)}`" :icon="Calculator" />
    <StatCard label="最终成绩" :value="score.totalScoreUnits == null ? '待批改' : `${formatScore(score.totalScoreUnits)} / ${formatScore(score.maxScoreUnits)}`"
      :icon="Medal" tone="mint" :detail="score.totalScoreUnits == null ? `作业满分 ${formatScore(score.maxScoreUnits)} 分` : undefined" />
  </div>
</template>

<style scoped>
.score-summary { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .8rem; }
@media (max-width: 460px) { .score-summary { grid-template-columns: 1fr; gap: .5rem; } }
</style>
