<script setup lang="ts">
// Tag each question of a homework version with knowledge points. Questions sharing a point
// are compared side by side in 学情分析, so the same wording should be reused: suggestions
// list the points this teacher has already used, most frequent first.
import { Check, Plus, Tags, X } from '@lucide/vue'
import { computed, ref, useId, watch } from 'vue'
import { questionTypes } from '../../app/format'
import type { Question } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import AppButton from '../../ui/components/AppButton.vue'
import AppNotice from '../../ui/components/AppNotice.vue'

export interface TaggableQuestion { id: string; type: Question['type']; content: string; knowledge: string[] }

const props = defineProps<{ versionId: string; questions: TaggableQuestion[]; suggestions: string[] }>()
const { pending, error, notice, issues, run, clear } = useOperation()
const problems = computed(() => issues.value.map(issue => {
  const index = props.questions.findIndex(question => issue.path === `questions.${question.id}`)
  return index < 0 ? issue : { path: `第 ${index + 1} 题`, message: issue.message }
}))
const id = useId()
const LIMIT = 8
const LENGTH = 40
const tags = ref<Record<string, string[]>>({})
const drafts = ref<Record<string, string>>({})
const hint = ref<Record<string, string>>({})
function reset() {
  tags.value = Object.fromEntries(props.questions.map(item => [item.id, [...item.knowledge]]))
  drafts.value = {}
  hint.value = {}
}
watch(() => [props.versionId, props.questions], reset, { immediate: true })
watch(tags, () => { if (notice.value) clear() }, { deep: true })

const dirty = computed(() => props.questions.some(item => (tags.value[item.id] ?? []).join('\u0000') !== item.knowledge.join('\u0000')))
/** Points already used anywhere (saved or on this page), for the shared datalist and quick-add chips. */
const known = computed(() => {
  const seen = new Set<string>()
  for (const name of [...Object.values(tags.value).flat(), ...props.suggestions]) seen.add(name)
  return [...seen]
})
const popular = computed(() => props.suggestions.slice(0, 12))

function addTo(question: string, raw: string) {
  const names = raw.split(/[,，、;；\n]/).map(name => name.trim().replace(/\s+/g, ' ')).filter(Boolean)
  const list = tags.value[question] ?? []
  hint.value[question] = ''
  for (const name of names) {
    if (name.length > LENGTH) { hint.value[question] = `知识点不超过 ${LENGTH} 个字符。`; continue }
    if (list.some(item => item.toLowerCase() === name.toLowerCase())) continue
    if (list.length >= LIMIT) { hint.value[question] = `每题最多 ${LIMIT} 个知识点。`; break }
    list.push(name)
  }
  tags.value[question] = list
  drafts.value[question] = ''
}
function remove(question: string, name: string) {
  tags.value[question] = (tags.value[question] ?? []).filter(item => item !== name)
}
function keydown(question: string, event: KeyboardEvent) {
  const value = drafts.value[question] ?? ''
  if ((event.key === 'Enter' || event.key === ',' || event.key === '，') && value.trim()) {
    event.preventDefault()
    addTo(question, value)
  } else if (event.key === 'Backspace' && !value && tags.value[question]?.length) {
    tags.value[question] = tags.value[question]!.slice(0, -1)
  }
}
/** A quick-add chip tags the question last focused (the first one before any is). */
const focused = ref('')
function quick(name: string) {
  const target = focused.value || props.questions[0]?.id
  if (target) addTo(target, name)
}

async function save() {
  for (const question of props.questions) if (drafts.value[question.id]?.trim()) addTo(question.id, drafts.value[question.id]!)
  await run({ type: 'knowledge:save', versionId: props.versionId, questions: Object.fromEntries(props.questions.map(item => [item.id, tags.value[item.id] ?? []])) })
}
</script>

<template>
  <section class="surface-card section-stack knowledge-editor" :aria-labelledby="`${id}-title`">
    <div class="section-heading">
      <div>
        <h2 :id="`${id}-title`"><Tags :size="20" aria-hidden="true" /> 标注知识点<span class="muted kn-optional">可选</span></h2>
        <p class="muted">可以不填。填写后，学情分析会多出按知识点的统计，相同知识点的题目放在一起比较；回车或逗号分隔，每题最多 {{ LIMIT }} 个，保存后已有成绩也会按新标注统计。</p>
      </div>
    </div>
    <div v-if="popular.length" class="kn-popular">
      <span class="muted">常用：</span>
      <button v-for="name in popular" :key="name" type="button" class="kn-quick" :disabled="pending" @click="quick(name)"><Plus :size="13" aria-hidden="true" />{{ name }}</button>
    </div>
    <datalist :id="`${id}-list`"><option v-for="name in known" :key="name" :value="name" /></datalist>
    <ol class="kn-questions">
      <li v-for="(question, index) in questions" :key="question.id" class="kn-question" :class="{ focused: focused === question.id }">
        <div class="kn-head"><strong>第 {{ index + 1 }} 题</strong><span class="muted">{{ questionTypes[question.type] }}</span></div>
        <p class="kn-content">{{ question.content || '（无题干文字）' }}</p>
        <div class="kn-field" @click="($event.currentTarget as HTMLElement).querySelector('input')?.focus()">
          <span v-for="name in tags[question.id]" :key="name" class="kn-tag">
            {{ name }}
            <button type="button" :aria-label="`移除知识点 ${name}`" :disabled="pending" @click.stop="remove(question.id, name)"><X :size="13" aria-hidden="true" /></button>
          </span>
          <input v-model="drafts[question.id]" :list="`${id}-list`" :disabled="pending" :maxlength="LENGTH * 3"
            :aria-label="`第 ${index + 1} 题的知识点`" :placeholder="tags[question.id]?.length ? '' : '如：循环、字符串'"
            @keydown="keydown(question.id, $event)" @focus="focused = question.id" @change="drafts[question.id]?.trim() && addTo(question.id, drafts[question.id]!)" />
        </div>
        <p v-if="hint[question.id]" class="kn-hint" role="status">{{ hint[question.id] }}</p>
      </li>
    </ol>
    <AppNotice :error="error" :issues="problems" :notice="notice" />
    <div class="kn-actions">
      <AppButton :loading="pending" :disabled="!dirty && !Object.values(drafts).some(value => value?.trim())" @click="save"><Check :size="17" aria-hidden="true" /> 保存知识点</AppButton>
      <AppButton v-if="dirty" variant="text" :disabled="pending" @click="reset">撤销修改</AppButton>
      <span v-if="dirty" class="muted">有未保存的修改</span>
    </div>
  </section>
</template>

<style scoped>
.knowledge-editor h2 { display: inline-flex; align-items: center; gap: .45rem; }
.kn-optional { font-size: .8rem; font-weight: 650; }
.knowledge-editor .section-heading p { margin-top: .25rem; font-size: .88rem; max-width: 70ch; }
.kn-popular { display: flex; flex-wrap: wrap; align-items: center; gap: .35rem; font-size: .85rem; }
.kn-quick { display: inline-flex; align-items: center; gap: .2rem; min-height: 28px; padding: .1rem .6rem; border: 1px dashed var(--app-outline); border-radius: 999px; background: none; color: var(--app-primary); font: inherit; font-size: .8rem; font-weight: 650; cursor: pointer; }
.kn-quick:hover { background: var(--app-primary-container); border-style: solid; }
.kn-questions { display: grid; gap: .6rem; margin: 0; padding: 0; list-style: none; }
.kn-question { display: grid; gap: .35rem; padding: .75rem .85rem; border-radius: 16px; background: var(--app-surface-low); transition: box-shadow .15s; }
.kn-question.focused { box-shadow: inset 0 0 0 1.5px color-mix(in srgb, var(--app-primary) 55%, transparent); }
.kn-head { display: flex; gap: .6rem; align-items: baseline; font-size: .9rem; }
.kn-content { font-size: .88rem; color: var(--app-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kn-field {
  display: flex; flex-wrap: wrap; align-items: center; gap: .35rem; min-height: 42px; padding: .3rem .45rem; border: 1px solid var(--app-border);
  border-radius: 12px; background: var(--app-surface); cursor: text;
}
.kn-field:focus-within { border-color: var(--app-primary); box-shadow: 0 0 0 3px color-mix(in srgb, var(--app-primary) 18%, transparent); }
.kn-field input { flex: 1 1 8rem; min-width: 6rem; border: 0; outline: 0; background: transparent; color: var(--app-on-surface); font: inherit; font-size: .9rem; padding: .25rem .2rem; }
.kn-tag { display: inline-flex; align-items: center; gap: .15rem; padding: .15rem .2rem .15rem .6rem; border-radius: 999px; background: var(--app-primary-container); color: var(--app-on-primary-container); font-size: .82rem; font-weight: 680; }
.kn-tag button { display: grid; place-items: center; width: 22px; height: 22px; border: 0; border-radius: 50%; background: none; color: inherit; cursor: pointer; }
.kn-tag button:hover { background: color-mix(in srgb, currentColor 14%, transparent); }
.kn-hint { font-size: .8rem; color: var(--app-error); }
.kn-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .6rem; }
</style>
