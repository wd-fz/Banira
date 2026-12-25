<script setup lang="ts">
import { disclosureLabel, formatDate, formatScore, retryLabel, timeZoneLabel } from '../../app/format'
import type { PublicationPreview } from '../../app/models'

/** Everything about to be published, to read once more before confirming. */
defineProps<{ preview: PublicationPreview; scheduled?: boolean }>()
</script>

<template>
  <div class="stack">
    <dl class="fact-list">
      <div><dt>作业</dt><dd>{{ preview.title }}</dd></div>
      <div><dt>作业版本</dt><dd>{{ preview.versionTitle }} · 版本 {{ preview.versionNumber }}</dd></div>
      <div><dt>题目</dt><dd>{{ preview.questionCount }} 题 · 总分 {{ formatScore(preview.maxScoreUnits) }} 分</dd></div>
      <div><dt>目标班级</dt><dd>{{ preview.classNames.join('、') }}</dd></div>
      <div><dt>截止时间</dt><dd>{{ preview.deadlineAt ? `${formatDate(preview.deadlineAt)} · ${timeZoneLabel()}` : '无截止时间' }}</dd></div>
      <div><dt>答案公开</dt><dd>{{ disclosureLabel(preview.solutionPolicy) }}</dd></div>
      <div><dt>作答规则</dt><dd>{{ retryLabel(preview.allowRetry) }}</dd></div>
    </dl>
    <p v-if="scheduled">当前 {{ preview.audienceCount }} 名学生，发布时将使用届时的班级名单。</p>
    <p v-else>作业将发布给 {{ preview.audienceCount }} 名学生。发布后不能改题，之后加入班级的学生需要在发布详情中补发。</p>
  </div>
</template>
