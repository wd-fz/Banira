<script setup lang="ts">
import type { Attempt } from '../../app/models'

/** Why a question handed in once is open again, with the teacher's hint. */
defineProps<{ retry: NonNullable<Attempt['retries']>[number] }>()
</script>

<template>
  <div class="retry-note" role="status">
    <p><strong>{{ retry.unavailable ? '首次判分服务暂不可用。' : '第一次作答不正确。' }}</strong>可再试一次，按最终得分计分。</p>
    <p v-if="retry.hint">教师提示：{{ retry.hint }}</p>
  </div>
</template>

<style scoped>
.retry-note { display: grid; gap: .2rem; padding: .72rem .9rem; border-radius: var(--app-radius-row); background: var(--app-gold); color: var(--app-on-gold); overflow-wrap: anywhere; }
</style>
