<script setup lang="ts">
import CheckField from '../../../ui/components/CheckField.vue'
import { computed, defineAsyncComponent, nextTick, ref, watch } from 'vue'
import { formatScore, optionLabel, questionTypes } from '../../../app/format'
import { authorQuestionTypes, newQuestion, textFormats, type AuthorQuestion, type AuthorQuestionType, type BlankRule } from '../../../app/homeworkEditor'
import type { ContentFormat, ProgramTest, Sample } from '../../../app/models'
import EditorButton from './EditorButton.vue'
import EditorField from './EditorField.vue'
import ScoreField from './ScoreField.vue'

const props = defineProps<{ lite?: boolean; disabled?: boolean; suggestions?: string[] }>()
const question = defineModel<AuthorQuestion>({ required: true })
const AppCodeEditor = defineAsyncComponent(() => import('../../../ui/components/AppCodeEditor.vue'))
const kinds = authorQuestionTypes.map(id => ({ id, text: questionTypes[id] }))
const truth = [{ id: 'true', text: '正确' }, { id: 'false', text: '错误' }]
const optionFormats = [{ id: '', text: '跟随题干' }, ...textFormats]
/** Preserve the HWF sum constraint even when scoring by pass rate. */
const assigned = computed(() => {
  const { blanks, tests } = question.value.grading
  if (!blanks && !tests) return question.value.maxScoreUnits
  return [...Object.values(blanks ?? {}), ...(tests ?? [])].reduce((sum, part) => sum + part.scoreUnits, 0)
})
const selectedType = ref<string>(question.value.type)
watch(() => question.value.type, value => { selectedType.value = value })

async function chooseType(type: string) {
  const source = question.value
  if (source.type === type) return
  selectedType.value = type
  if (!window.confirm('切换题型会重置选项、填空及判分规则。继续切换？')) {
    await nextTick()
    selectedType.value = source.type
    return
  }
  const target = newQuestion(type as AuthorQuestionType, source.id)
  question.value = {
    ...target,
    content: source.content, contentFormat: source.contentFormat, maxScoreUnits: source.maxScoreUnits,
    explanation: source.explanation, explanationFormat: source.explanationFormat,
    knowledgePoints: source.knowledgePoints,
  }
}

function nextId(items: { id: string }[], prefix: string) {
  const ids = new Set(items.map(item => item.id))
  let index = items.length + 1
  while (ids.has(prefix + index)) index += 1
  return prefix + index
}

function addOption() {
  const options = question.value.options ??= []
  options.push({ id: nextId(options, 'option'), text: '' })
}

function removeOption(index: number) {
  const options = question.value.options
  const removed = options?.splice(index, 1)[0]
  if (!removed) return
  const rule = question.value.grading
  if (rule.answer === removed.id) rule.answer = options?.[0]?.id ?? ''
  if (rule.answers) rule.answers = rule.answers.filter(value => value !== removed.id)
}

function selectOption(id: string, checked: boolean) {
  if (question.value.type === 'single_choice') {
    question.value.grading.answer = id
    return
  }
  const selected = question.value.grading.answers ?? []
  question.value.grading.answers = checked
    ? [...selected, id] : selected.filter(value => value !== id)
}

function blankRule(id: string): BlankRule {
  return question.value.grading.blanks?.[id] ?? { accepted: [], scoreUnits: 0 }
}

function setBlankRule(id: string, field: Partial<BlankRule>) {
  const entries = question.value.grading.blanks ??= {}
  entries[id] = { ...blankRule(id), ...field }
}

function addBlank() {
  const blanks = question.value.blanks ??= []
  const id = nextId(blanks, 'part')
  blanks.push({ id, label: '' })
  setBlankRule(id, { accepted: [''], scoreUnits: 100 })
  if (question.value.type === 'programming') question.value.code = (question.value.code ?? '') + '\n{{' + id + '}}'
}

function removeBlank(index: number) {
  const removed = question.value.blanks?.splice(index, 1)[0]
  if (!removed) return
  delete question.value.grading.blanks?.[removed.id]
  if (question.value.type === 'programming') question.value.code = question.value.code?.replaceAll('{{' + removed.id + '}}', '')
}

function setAccepted(id: string, index: number, value?: string) {
  const accepted = [...blankRule(id).accepted]
  if (value === undefined) accepted.splice(index, 1)
  else accepted[index] = value
  setBlankRule(id, { accepted })
}

function addSample() {
  const samples: Sample[] = question.value.samples ??= []
  samples.push({ input: '', output: '' })
}

function addTest() {
  const tests: ProgramTest[] = question.value.grading.tests ??= []
  tests.push({ input: '', output: '', scoreUnits: 100 })
}

function removeTest(index: number) {
  const rule = question.value.grading
  rule.tests?.splice(index, 1)
  if (!rule.tests?.length) delete rule.fullCreditOnPass
}

const commonTags = ['输入输出', '变量', '数据类型', '条件分支', '比较运算', '循环', '字符串', '列表', '函数', '内置函数', '算术运算', '逻辑运算', '索引与切片', '计数与累加', '综合应用']
const knowledgeHints = computed(() => {
  const tags = question.value.knowledgePoints ?? []
  const search = tags.at(-1)?.trim().toLowerCase() ?? ''
  const unique = new Set([...props.suggestions ?? [], ...commonTags])
  return [...unique].filter(tag => !tags.includes(tag) && (!search || tag.toLowerCase().includes(search))).slice(0, 8)
})

function chooseTag(tag: string) {
  const tags = [...question.value.knowledgePoints ?? []]
  const last = tags.at(-1)?.trim().toLowerCase()
  if (last && tag.toLowerCase().includes(last)) tags.pop()
  question.value.knowledgePoints = [...tags, tag]
  trimKnowledge()
}

function trimKnowledge() {
  if (question.value.knowledgePoints) {
    question.value.knowledgePoints = [...new Set(question.value.knowledgePoints.map(value => value.trim()).filter(Boolean))]
  }
}
</script>

<template>
  <div class="stack">
    <div class="form-grid compact">
      <EditorField :lite="props.lite" :disabled="disabled" label="题型" :options="kinds" :model-value="selectedType" @update:model-value="chooseType" />
      <ScoreField :lite="lite" :disabled="disabled" label="满分（分）"
        :model-value="question.maxScoreUnits" @update:model-value="question.maxScoreUnits = $event ?? 0" />
      <EditorField :lite="lite" :disabled="disabled" label="题干格式" :options="textFormats" :model-value="question.contentFormat ?? 'plain'"
        @update:model-value="question.contentFormat = $event as ContentFormat" />
    </div>
    <EditorField v-model="question.content" :lite="lite" :disabled="disabled" label="题干" :rows="5" :maxlength="20000" />
    <p v-if="assigned !== question.maxScoreUnits" class="points-check">
      各空和隐藏用例共 {{ formatScore(assigned) }} 分，本题满分 {{ formatScore(question.maxScoreUnits) }} 分，两者须相等。
      <EditorButton :lite="lite" quiet :disabled="disabled || !assigned" @click="question.maxScoreUnits = assigned">将满分改为 {{ formatScore(assigned) }} 分</EditorButton>
    </p>
    <div v-if="question.options" class="stack">
      <h3>选项与答案</h3>
      <div v-for="(option, index) in question.options" :key="option.id" class="option-editor">
        <EditorField v-model="option.text" :lite="lite" :disabled="disabled" :label="'选项 ' + optionLabel(index)" :maxlength="12000" />
        <EditorField :lite="lite" :disabled="disabled" :label="'选项 ' + optionLabel(index) + ' 格式'" :options="optionFormats"
          :model-value="option.textFormat ?? ''" @update:model-value="option.textFormat = ($event || undefined) as ContentFormat | undefined" />
        <CheckField data-editor-field="正确选项" :lite="lite" :disabled="disabled"
          :radio-group="question.type === 'single_choice' ? 'answer-' + question.id : undefined"
          :label="optionLabel(index) + ' 是正确选项'" :value="option.id"
          :model-value="question.grading.answers?.includes(option.id) ?? question.grading.answer === option.id"
          @update:model-value="selectOption(option.id, $event)" />
        <EditorButton :lite="lite" quiet :disabled="disabled || question.options.length <= 2" @click="removeOption(index)">删除选项 {{ optionLabel(index) }}</EditorButton>
      </div>
      <div><EditorButton :lite="lite" :disabled="disabled || question.options.length >= 100" @click="addOption">添加选项</EditorButton></div>
    </div>
    <EditorField v-if="question.type === 'true_false'" :lite="lite" :disabled="disabled" label="正确答案" :options="truth"
      :model-value="String(question.grading.answer)" @update:model-value="question.grading.answer = $event === 'true'" />
    <template v-if="question.blanks">
      <h3>填空与判分</h3>
      <fieldset v-for="(blank, index) in question.blanks" :key="blank.id" class="stack part-editor" :disabled="disabled">
        <legend>第 {{ index + 1 }} 空<template v-if="question.type === 'programming'">，代码中写作 {{ '{' + '{' + blank.id + '}' + '}' }}</template></legend>
        <div class="form-grid">
          <EditorField :lite="lite" label="提示文字" :field="`blank-${index}-label`" :model-value="blank.label ?? ''" @update:model-value="blank.label = $event" />
          <ScoreField :lite="lite" label="本空分值（分）" :field="`blank-${index}-score`" :model-value="blankRule(blank.id).scoreUnits"
            @update:model-value="setBlankRule(blank.id, { scoreUnits: $event ?? 0 })" />
        </div>
        <div v-for="(value, number) in blankRule(blank.id).accepted" :key="number" class="answer-editor">
          <EditorField :lite="lite" :label="'可接受答案 ' + (number + 1)" code :field="`blank-${index}-answer-${number}`" :model-value="value" :rows="2"
            @update:model-value="setAccepted(blank.id, number, $event)" />
          <EditorButton :lite="lite" quiet :disabled="blankRule(blank.id).accepted.length <= 1" @click="setAccepted(blank.id, number)">删除此答案</EditorButton>
        </div>
        <div class="button-row">
          <EditorButton :lite="lite" :disabled="blankRule(blank.id).accepted.length >= 100"
            @click="setAccepted(blank.id, blankRule(blank.id).accepted.length, '')">添加可接受答案</EditorButton>
          <EditorButton :lite="lite" quiet :disabled="question.blanks.length <= 1" @click="removeBlank(index)">删除此填空</EditorButton>
        </div>
        <div class="check-group">
          <CheckField :lite="lite" :model-value="blankRule(blank.id).trim ?? true"
            @update:model-value="setBlankRule(blank.id, { trim: $event })" :disabled="disabled">
            去除首尾空白
          </CheckField>
          <CheckField :lite="lite" :model-value="blankRule(blank.id).caseSensitive ?? true"
            @update:model-value="setBlankRule(blank.id, { caseSensitive: $event })" :disabled="disabled">
            区分大小写
          </CheckField>
          <CheckField v-if="question.type === 'programming'" :lite="lite" :model-value="blankRule(blank.id).ignoreSpaces ?? false"
            @update:model-value="setBlankRule(blank.id, { ignoreSpaces: $event })" :disabled="disabled">
            忽略代码空格
          </CheckField>
        </div>
      </fieldset>
      <div><EditorButton :lite="lite" :disabled="disabled || question.blanks.length >= 100" @click="addBlank">添加填空</EditorButton></div>
    </template>
    <template v-if="question.type === 'programming' || question.type === 'programming_full'">
      <EditorField v-if="question.type === 'programming'" :lite="lite" :disabled="disabled" label="代码模板" code :rows="8"
        :model-value="question.code ?? ''" @update:model-value="question.code = $event" />
      <template v-else>
        <EditorField v-if="lite" lite :disabled="disabled" label="起始代码" :rows="8"
          :model-value="question.starterCode ?? ''" @update:model-value="question.starterCode = $event" />
        <template v-else>
          <h3>起始代码</h3>
          <div data-editor-field="起始代码">
            <AppCodeEditor :disabled="disabled" label="起始代码" :model-value="question.starterCode ?? ''" @update:model-value="question.starterCode = $event" />
          </div>
        </template>
        <EditorField :lite="lite" :disabled="disabled" label="参考程序（可选）" code :rows="8"
          :model-value="question.grading.referenceCode ?? ''" @update:model-value="question.grading.referenceCode = $event || undefined" />
        <CheckField :lite="lite" v-model="question.grading.releaseReference" :disabled="disabled">随答案一起公开参考程序</CheckField>
      </template>
      <div class="field-note">
        <CheckField data-editor-field="忽略输入提示" :lite="lite" v-model="question.ignoreInputPrompts" :disabled="disabled">试运行和判分时忽略 input() 的提示文字</CheckField>
        <p class="app-field-hint">默认计入输出。开启后，print() 打印的所有内容仍参与比较。</p>
      </div>
      <h3>公开示例</h3>
      <fieldset v-for="(sample, index) in question.samples ?? []" :key="index" class="stack part-editor" :disabled="disabled">
        <legend>示例 {{ index + 1 }}</legend>
        <div class="form-grid">
          <EditorField v-model="sample.input" :lite="lite" label="示例输入" code :field="`sample-${index}-input`" :rows="2" />
          <EditorField v-model="sample.output" :lite="lite" label="示例输出" code :field="`sample-${index}-output`" :rows="2" />
        </div>
        <EditorButton :lite="lite" quiet @click="question.samples?.splice(index, 1)">删除示例</EditorButton>
      </fieldset>
      <div><EditorButton :lite="lite" :disabled="disabled || (question.samples?.length ?? 0) >= 10" @click="addSample">添加示例</EditorButton></div>
      <h3>隐藏用例</h3>
      <p>每组隐藏用例权重相同，得分为满分 × 通过组数 ÷ 总组数。填写的分值仅用于核对文件总分。</p>
      <p v-if="question.type === 'programming'">未设置隐藏用例时，按各空的答案和分值计分。</p>
      <fieldset v-for="(test, index) in question.grading.tests ?? []" :key="index" class="stack part-editor" :disabled="disabled">
        <legend>隐藏用例 {{ index + 1 }}</legend>
        <div class="form-grid">
          <EditorField :lite="lite" :model-value="test.input ?? ''" label="用例输入" code :field="`test-${index}-input`" :rows="2" @update:model-value="test.input = $event" />
          <EditorField v-model="test.output" :lite="lite" label="期望输出" code :field="`test-${index}-output`" :rows="2" />
          <ScoreField :lite="lite" label="用例分值（分）" :field="`test-${index}-score`" :model-value="test.scoreUnits" @update:model-value="test.scoreUnits = $event ?? 0" />
        </div>
        <EditorButton :lite="lite" quiet @click="removeTest(index)">删除用例</EditorButton>
      </fieldset>
      <div data-editor-field="添加隐藏用例"><EditorButton :lite="lite" :disabled="disabled || (question.grading.tests?.length ?? 0) >= (question.type === 'programming_full' ? 10 : 20)" @click="addTest">添加隐藏用例</EditorButton></div>
    </template>
    <div class="tag-field">
      <EditorField :lite="lite" :disabled="disabled" label="知识点（每行一个）" :rows="3" :model-value="question.knowledgePoints?.join('\n') ?? ''"
        @update:model-value="question.knowledgePoints = $event.split('\n')" @focusout="trimKnowledge" />
      <div v-if="!disabled && knowledgeHints.length" class="button-row" role="group" aria-label="知识点建议">
        <span class="muted">常用知识点</span>
        <EditorButton v-for="tag in knowledgeHints" :key="tag" :lite="lite" :size="lite ? undefined : 'xs'" @pointerdown.prevent @click="chooseTag(tag)">{{ tag }}</EditorButton>
      </div>
    </div>
    <div class="field-note">
      <EditorField :lite="lite" :disabled="disabled" label="重试提示（可选）" :rows="2" :maxlength="500"
        :model-value="question.grading.retryHint ?? ''" @update:model-value="question.grading.retryHint = $event || undefined" />
      <p class="app-field-hint">仅在发布时允许再试一次、学生首次作答未得满分时显示。请勿填写标准答案或隐藏用例。</p>
    </div>
    <EditorField :lite="lite" :disabled="disabled" label="解析格式" :options="textFormats" :model-value="question.explanationFormat ?? 'plain'"
      @update:model-value="question.explanationFormat = $event as ContentFormat" />
    <EditorField :lite="lite" :disabled="disabled" label="答案公开时显示的解析" :rows="4" :maxlength="20000"
      :model-value="question.explanation ?? ''" @update:model-value="question.explanation = $event" />
  </div>
</template>
