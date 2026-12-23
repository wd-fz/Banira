<script setup lang="ts">
import { disclosureLabel, formatDeadline, formatScore, retryLabel, timeZoneLabel } from '../../app/format'
import type { PublicationPreview } from '../../app/models'

defineProps<{ preview: PublicationPreview; scheduled?: boolean }>()
</script>

<template>
  <div class="stack">
    <p><strong>{{ preview.title }}</strong></p>
    <p>作业版本 · {{ preview.versionTitle }} · 版本 {{ preview.versionNumber }}</p>
    <p>共 {{ preview.questionCount }} 题 · 总分 {{ formatScore(preview.maxScoreUnits) }} 分</p>
    <p>目标班级 · {{ preview.classNames.join('、') }}</p>
    <p v-if="scheduled">当前 {{ preview.audienceCount }} 名学生，发布时将使用届时的班级名单。</p>
    <p v-else>作业将发布给 {{ preview.audienceCount }} 名学生。</p>
    <p>{{ formatDeadline(preview.deadlineAt) }}{{ preview.deadlineAt ? ' · ' + timeZoneLabel() : '' }}</p>
    <p><strong>{{ disclosureLabel(preview.solutionPolicy) }}</strong>。{{ retryLabel(preview.allowRetry) }}</p>
  </div>
</template>
