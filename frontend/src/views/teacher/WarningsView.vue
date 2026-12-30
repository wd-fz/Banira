<script setup lang="ts">
import { RotateCcw } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import { useLearningWarnings, warningKinds, warningRules, type LearningWarnings } from '../../app/learningWarnings'
import AppButton from '../../ui/components/AppButton.vue'
import AppChip from '../../ui/components/AppChip.vue'
import AppSelect from '../../ui/components/AppSelect.vue'
import AppTable from '../../ui/components/AppTable.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import StatCard from '../../ui/components/StatCard.vue'

const props = defineProps<{ model: LearningWarnings }>()
const { group, kind, from, to, filtered, overview, missing, empty, rows, update, page, reset } = useLearningWarnings(() => props.model)
const headers = [
  { id: 'student', label: '学生' }, { id: 'group', label: '当前班级' }, { id: 'reason', label: '预警原因' },
  { id: 'score', label: '已出分作业均分' }, { id: 'completion', label: '作业完成度' },
]
</script>

<template>
  <div class="page-stack">
    <PageHeading title="学情预警" description="先按年级排名，再筛选班级。点击学生姓名查看个人学情。"
      :back="{ to: overview, label: '学情分析' }">
      <template v-if="filtered" #actions>
        <AppButton variant="text" @click="reset"><RotateCcw :size="16" aria-hidden="true" /> 清除筛选</AppButton>
      </template>
    </PageHeading>
    <section class="surface-card warning-filters" aria-label="预警筛选">
      <AppSelect label="班级" :model-value="group" :options="model.classes" placeholder="全部班级" @update:model-value="update({ class: $event || undefined })" />
      <AppSelect label="预警类型" :model-value="kind" :options="warningKinds" placeholder="全部预警" @update:model-value="update({ kind: $event || undefined })" />
      <AppTextField label="发布日期从" type="date" :model-value="from" :max="to || undefined" @change="update({ from: ($event.target as HTMLInputElement).value || undefined })" />
      <AppTextField label="到" type="date" :model-value="to" :min="from || undefined" @change="update({ to: ($event.target as HTMLInputElement).value || undefined })" />
    </section>
    <section class="stat-grid warning-counts" aria-label="当前班级范围内的预警人数">
      <StatCard label="预警学生" :value="model.counts.total" detail="同年级去重" />
      <StatCard label="均分低" :value="model.counts.average" detail="年级后 10%" />
      <StatCard label="完成度低" :value="model.counts.completion" detail="年级后 20%" />
      <StatCard label="两项同时预警" :value="model.counts.both" detail="需优先关注" />
    </section>
    <div v-if="missing.length" class="surface-card stack">
      <strong>以下班级尚未填写年级，暂不参与预警</strong>
      <div class="button-row">
        <RouterLink v-for="room in missing" :key="room.id" :to="{ name: 'teacher-class', params: { id: room.id } }">{{ room.text }} · 去填写</RouterLink>
      </div>
    </div>
    <details class="surface-card warning-rules">
      <summary>查看计算规则和年级人数</summary>
      <ul>
        <li v-for="rule in warningRules" :key="rule">{{ rule }}</li>
      </ul>
      <p v-for="item in model.cohorts" :key="item.grade"><strong>{{ item.grade }}</strong> · 在班 {{ item.students }} 人，均分排名 {{ item.averageCount }} 人，完成度排名 {{ item.completionCount }} 人</p>
    </details>
    <section class="section-stack">
      <div class="section-heading">
        <h2>预警名单 <span class="muted">{{ rows.total }} 人</span></h2>
        <p class="muted">排名从低到高，分母为同年级参与该项排名的人数。</p>
      </div>
      <AppTable label="预警名单" :headers="headers" :rows="rows" :empty="empty" @page="page">
        <template #default="{ row }">
          <td>
            <RouterLink :to="row.detail">{{ row.displayName }}</RouterLink>
            <small class="muted">{{ row.username }}</small>
          </td>
          <td data-label="当前班级">{{ row.classes }}</td>
          <td data-label="预警原因">
            <div class="button-row">
              <AppChip v-if="row.lowAverage" tone="error">均分低</AppChip>
              <AppChip v-if="row.lowCompletion" tone="warning">完成度低</AppChip>
            </div>
          </td>
          <td data-label="已出分作业均分">
            <div>
              <strong>{{ row.average == null ? '—' : row.average + ' 分' }}</strong> · {{ row.graded }} 份
              <small class="muted">{{ row.averageLabel }}</small>
            </div>
          </td>
          <td data-label="作业完成度">
            <div>
              <strong>{{ row.completion }}%</strong> · {{ row.submitted }}/{{ row.assigned }} 份
              <small class="muted">{{ row.completionLabel }}</small>
            </div>
          </td>
        </template>
      </AppTable>
    </section>
  </div>
</template>

<style scoped>
.warning-filters { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 1rem; }
.warning-rules summary { cursor: pointer; font-weight: 600; }
.warning-rules ul { padding-left: 1.25rem; }
.warning-rules li + li { margin-top: .4rem; }
td small { display: block; margin-top: .25rem; }
@media (max-width: 960px) {
  .warning-filters { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 650px) {
  .warning-counts { grid-auto-flow: row; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  td[data-label] > div { text-align: right; }
}
@media (max-width: 480px) {
  .warning-filters { grid-template-columns: minmax(0, 1fr); }
}
</style>
