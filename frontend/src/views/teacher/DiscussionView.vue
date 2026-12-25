<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { DiscussionQuestion } from '../../app/analytics'
import { optionLabel, questionTypes, verdictLabels } from '../../app/format'
import EditorButton from './editor/EditorButton.vue'

const props = defineProps<{ model: { questions: DiscussionQuestion[] }; lite?: boolean }>()
// The same screen as the classroom's projection.
if (!props.lite) void import('../live/classroom.css')
const RichContent = defineAsyncComponent(() => import('../../ui/components/RichContent.vue'))
const AppVerdict = defineAsyncComponent(() => import('../../ui/components/AppVerdict.vue'))
const route = useRoute()
const heading = ref<HTMLElement>()
const position = ref(0)
const showExplanation = ref(false)
const current = computed(() => props.model.questions[position.value])
const labels = { ...verdictLabels, NO_TESTS: '没有用例判定记录' }
const back = computed(() => ({
  name: 'teacher-analytics', query: {
    assignment: String(route.params.id), class: route.query.class, from: route.query.from, to: route.query.to,
  },
}))

watch(() => [props.model.questions, route.query.question], () => {
  position.value = Math.max(0, props.model.questions.findIndex(q => q.number === Number(route.query.question)))
  showExplanation.value = false
}, { immediate: true })
function move(delta: number) {
  const index = position.value + delta
  if (!props.model.questions[index]) return
  showExplanation.value = false
  position.value = index
  void nextTick(() => { heading.value?.focus({ preventScroll: true }); window.scrollTo(0, 0) })
}
function navigate(event: KeyboardEvent) {
  if (event.metaKey || event.altKey || event.ctrlKey || event.shiftKey) return
  if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
    event.preventDefault()
    move(event.key === 'ArrowLeft' ? -1 : 1)
  }
}
window.addEventListener('keydown', navigate)
onUnmounted(() => window.removeEventListener('keydown', navigate))
</script>

<template>
  <div class="live-projection discussion-page">
    <header>
      <RouterLink class="back-link" :to="back">返回教师分析</RouterLink>
      <h1 v-if="!lite" id="page-title" tabindex="-1">匿名讲评</h1>
      <p>按得分率从低到高 · {{ current ? position + 1 : 0 }} / {{ model.questions.length }}</p>
    </header>
    <p v-if="!current" role="status">此日期范围没有可讲评的题目。</p>
    <article v-else :key="current.number">
      <div class="live-round-header">
        <h2 ref="heading" tabindex="-1">第 {{ current.number }} 题 · {{ questionTypes[current.type] }}</h2>
        <p>得分率 {{ current.rate == null ? '暂无' : current.rate + '%' }} · 提交 {{ current.submitted }} 人 · 已判 {{ current.graded }} 人 · 空白 {{ current.empty }} 人</p>
      </div>
      <p v-if="lite">{{ current.content }}</p>
      <RichContent v-else class="question-text" :value="current.content" :format="current.contentFormat" no-links />
      <pre v-if="current.code" class="discussion-code">{{ current.code }}</pre>
      <ul v-if="current.choices.length" class="choice-list live-choices" :data-many="current.choices.length > 4 || undefined" aria-label="选项分布">
        <li v-for="(choice, index) in current.choices" :key="index" class="choice discussion-choice" :data-tone="choice.correct ? 'correct' : undefined">
          <strong v-if="current.type !== 'true_false'" class="answer-bubble" :data-multiple="current.type === 'multiple_choice' || undefined">{{ optionLabel(index) }}<span class="sr-only">.</span></strong>
          <template v-if="lite">
            <span>{{ choice.text }}</span>
            <strong v-if="choice.correct">✓ 正确选项</strong>
          </template>
          <template v-else>
            <RichContent class="choice-text" :value="choice.text" :format="choice.format" inline no-links />
            <span v-if="choice.correct" class="choice-notes"><AppVerdict :result="{ state: 'correct', text: '正确选项' }" /></span>
          </template>
          <span class="live-bar">
            <progress :value="choice.count" :max="current.submitted || 1" :aria-label="(current.type === 'true_false' ? choice.text : '选项 ' + optionLabel(index)) + ' 的人数'" />
            <strong>{{ choice.count }} 人</strong>
          </span>
        </li>
      </ul>
      <p v-if="current.type === 'multiple_choice'" class="muted">多选题按各选项人数分别统计。</p>
      <section v-for="(blank, i) in current.blanks" :key="i" class="discussion-part">
        <h3>{{ blank.label }} · 常见错答</h3>
        <ul v-if="blank.wrong.length" class="blank-results"><li v-for="entry in blank.wrong" :key="entry.text"><code>{{ entry.text }}</code>{{ ' ' }}<strong>{{ entry.count }} 人</strong></li></ul>
        <p class="muted">未填 {{ blank.empty }} 人 · 其他错答 {{ blank.other }} 人</p>
      </section>
      <p v-if="current.blanks.length" class="muted">只展示至少两人填写的常见错答，最多五种。</p>
      <section v-if="current.verdicts.length" class="discussion-part">
        <h3>编程判定</h3>
        <ul class="blank-results"><li v-for="entry in current.verdicts" :key="entry.category"><span>{{ labels[entry.category] }}</span>{{ ' ' }}<strong>{{ entry.count }} 人</strong></li></ul>
        <p class="muted">同一人在每个类别只计一次，全部用例通过才计入「通过」。</p>
      </section>
      <section v-if="current.explanation && showExplanation" class="live-explanation">
        <h3>解析</h3>
        <pre v-if="lite">{{ current.explanation }}</pre>
        <RichContent v-else :value="current.explanation" :format="current.explanationFormat" no-links />
      </section>
    </article>
    <nav v-if="current" aria-label="讲评翻页" class="button-row">
      <EditorButton :lite="lite" :disabled="position === 0" @click="move(-1)">上一题</EditorButton>
      <EditorButton v-if="current.explanation" :lite="lite" :aria-expanded="showExplanation" @click="showExplanation = !showExplanation">
        {{ showExplanation ? '收起解析' : '显示解析' }}
      </EditorButton>
      <EditorButton :lite="lite" primary :disabled="position + 1 === model.questions.length" @click="move(1)">下一题</EditorButton>
    </nav>
  </div>
</template>
