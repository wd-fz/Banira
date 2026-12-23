<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import type { QuizReport } from '../../app/live'
import { useOperation } from '../../app/useOperation'
import EditorButton from '../teacher/editor/EditorButton.vue'
import LiveChoices from './LiveChoices.vue'

const props = defineProps<{ quizId: string; lite?: boolean }>()
const RichContent = defineAsyncComponent(() => import('../../ui/components/RichContent.vue'))
const report = ref<QuizReport>()
const { run, pending, error } = useOperation()
const name = (person: QuizReport['members'][number]) => person.displayName + '（' + person.username + '）'
const absent = computed(() => report.value?.members.filter(person => !person.joined).map(name) ?? [])
const names = computed(() => new Map(report.value?.members.map(person => [person.id, name(person)])))
async function toggle() {
  if (report.value) {
    report.value = undefined
    return
  }
  const response = await run({ type: 'live:report', id: props.quizId })
  report.value = response?.quizReport
}
</script>

<template>
  <section class="surface-card section-stack" aria-label="课后报告">
    <div class="section-heading">
      <h2>课后报告</h2>
      <EditorButton :lite="lite" :disabled="pending" @click="toggle">{{ report ? '收起并隐藏名单' : '查看课后报告' }}</EditorButton>
    </div>
    <p class="muted">报告含学生姓名和账号，仅供教师查看。请在停止共享此页面后打开。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="report">
      <p>应到 {{ report.members.length }} 人 · 已加入 {{ report.members.length - absent.length }} 人 · 未加入 {{ absent.length }} 人</p>
      <p v-if="absent.length">未加入名单：{{ absent.join('、') }}</p>
      <p class="muted">正确率按已作答人数计算，填空题全部答对才计为正确。未作答名单只列已经加入课堂的学生。</p>
      <article v-for="row in report.rounds" :key="row.number" class="section-stack report-round">
        <h3>第 {{ row.number }} 题 · {{ !row.opened ? '未开放' : row.correctRate == null ? '无人作答' : '正确率 ' + row.correctRate + '%' }}</h3>
        <p v-if="lite">{{ row.question.content }}</p>
        <RichContent v-else :value="row.question.content" :format="row.question.contentFormat" no-links />
        <template v-if="row.opened">
          <p>已答 {{ row.responseCount }} 人 · 答对 {{ row.correctCount }} 人 · 未答 {{ row.missing.length }} 人</p>
          <p v-if="row.missing.length">未作答名单：{{ row.missing.map(id => names.get(id)).join('、') }}</p>
          <LiveChoices :lite="lite" :question="row.question" :distribution="row.distribution" :responses="row.responseCount" />
        </template>
      </article>
    </template>
  </section>
</template>
