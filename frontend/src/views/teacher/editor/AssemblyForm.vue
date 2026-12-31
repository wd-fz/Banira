<script setup lang="ts">
import CheckField from '../../../ui/components/CheckField.vue'
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { authorQuestionTypes, type AssemblyGroup, type AssemblyPreview, type AuthorQuestionType } from '../../../app/homeworkEditor'
import { formatScore, questionTypes } from '../../../app/format'
import { useOperation } from '../../../app/useOperation'
import EditorButton from './EditorButton.vue'
import EditorField from './EditorField.vue'
import EditorIssues from './EditorIssues.vue'
import ScoreField from './ScoreField.vue'

defineProps<{ lite?: boolean }>()
const router = useRouter()
const { error, issues, pending, run } = useOperation()
const title = ref('')
const seed = ref('')
const result = ref<AssemblyPreview>()
const kinds = [
  { id: '', text: '全部题型' },
  ...authorQuestionTypes.map(id => ({ id, text: questionTypes[id] })),
]
const matches = [{ id: 'all', text: '包含全部知识点' }, { id: 'any', text: '包含任一知识点' }]
function group(): AssemblyGroup {
  return { kind: null, knowledge: [], match: 'all', minDifficulty: 1, maxDifficulty: 5, count: 1, scoreUnits: null, locked: [] }
}
const groups = ref([group()])

function lock(index: number, revisionId: string, checked: boolean) {
  const rule = groups.value[index]
  if (rule) rule.locked = checked ? [...rule.locked, revisionId] : rule.locked.filter(id => id !== revisionId)
}

async function assemble(mode: 'preview' | 'create') {
  const response = await run({ type: mode === 'preview' ? 'assembly:preview' : 'assembly:create',
    input: { title: title.value, seed: seed.value || null, groups: groups.value.map(rule => ({
      ...rule, knowledge: rule.knowledge.filter(Boolean),
    })) },
  })
  if (response?.assembly) {
    result.value = response.assembly
    seed.value = response.assembly.seed
  }
  if (response?.draft) await router.push({ name: 'teacher-editor', params: { id: response.draft.id } })
}

function resample() {
  seed.value = ''
  return assemble('preview')
}
</script>

<template>
  <details class="surface-card">
    <summary>随机组卷</summary>
    <div class="form-grid">
      <EditorField v-model="title" :lite="lite" label="试卷名称" :maxlength="160" />
      <EditorField v-model="seed" :lite="lite" label="随机种子（可留空）" :maxlength="80" />
    </div>
    <fieldset v-for="(rule, index) in groups" :key="index" :data-editor-group="index" class="stack part-editor" :disabled="pending">
      <legend>抽题组 {{ index + 1 }}</legend>
      <div class="form-grid">
        <EditorField :lite="lite" :options="kinds" label="题型" :model-value="rule.kind ?? ''"
          @update:model-value="rule.kind = ($event || null) as AuthorQuestionType | null; rule.locked = []" />
        <EditorField :lite="lite" label="知识点（逗号分隔）" :model-value="rule.knowledge.join(',')"
          @update:model-value="rule.knowledge = $event.split(/[,，]/).map(value => value.trim()); rule.locked = []" />
        <EditorField :lite="lite" :options="matches" label="知识点匹配" :model-value="rule.match" @update:model-value="rule.match = $event === 'all' ? 'all' : 'any'" />
      </div>
      <div class="form-grid">
        <EditorField :lite="lite" type="number" label="题数" :model-value="String(rule.count)" @update:model-value="rule.count = Number($event)" />
        <EditorField :lite="lite" type="number" label="最低难度" :model-value="String(rule.minDifficulty)"
          @update:model-value="rule.minDifficulty = Number($event); rule.locked = []" />
        <EditorField :lite="lite" type="number" label="最高难度" :model-value="String(rule.maxDifficulty)"
          @update:model-value="rule.maxDifficulty = Number($event); rule.locked = []" />
        <ScoreField v-model="rule.scoreUnits" :lite="lite" optional label="每题分值（分，可留空）" />
      </div>
      <ul v-if="result?.groups[index]" class="row-list">
        <li v-for="item in result.groups[index]" :key="item.revisionId">
          <CheckField :lite="lite" :model-value="rule.locked.includes(item.revisionId)" @update:model-value="lock(index, item.revisionId, $event)">
            锁定 {{ item.question.content }} · {{ formatScore(item.question.maxScoreUnits) }} 分
          </CheckField>
        </li>
      </ul>
      <EditorButton :lite="lite" quiet :disabled="groups.length === 1" @click="groups.splice(index, 1); result = undefined">删除本组</EditorButton>
    </fieldset>
    <p v-if="error" role="alert">{{ error }}</p>
    <EditorIssues :issues="issues" :lite="lite" assembly />
    <div class="button-row">
      <EditorButton :lite="lite" :disabled="pending || groups.length >= 30" @click="groups.push(group())">添加抽题组</EditorButton>
      <EditorButton :lite="lite" :disabled="pending" @click="assemble('preview')">预览组卷</EditorButton>
      <EditorButton v-if="result" :lite="lite" :disabled="pending" @click="resample">重抽未锁定题</EditorButton>
      <EditorButton v-if="result" :lite="lite" :disabled="pending" primary @click="assemble('create')">生成作业草稿</EditorButton>
    </div>
  </details>
</template>
