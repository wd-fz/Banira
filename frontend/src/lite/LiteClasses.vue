<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { classChangeText, transferNote, useClassManagement } from '../app/classManagement'
import type { TemporaryCredential, UiAction } from '../app/controller'
import type { ClassDetail, ClassSummary, ListPage } from '../app/models'
import { useOperation } from '../app/useOperation'
import { fields, file, text } from './form'
import LiteNotice from './LiteNotice.vue'
import LitePagination from './LitePagination.vue'
import SchoolImport from '../views/teacher/SchoolImport.vue'
import SpreadsheetImport from '../views/teacher/SpreadsheetImport.vue'

const props = defineProps<{ model: ClassDetail | ListPage<ClassSummary> }>()
const { recycled, checked, target, all, selectPage, search, applied, find } = useClassManagement(() => props.model)
const { run, pending, error, issues, notice } = useOperation()
const credentials = ref<TemporaryCredential[]>([])
const resetting = ref(false)

async function saveGroup(event: Event, classId?: string) {
  const data = fields(event)
  const form = event.currentTarget as HTMLFormElement
  const group = { name: text(data, 'name').trim(), grade: text(data, 'grade').trim() }
  const saved = await run(classId ? { type: 'class:edit', classId, ...group } : { type: 'class:create', ...group })
  if (saved && !classId) form.reset()
}

async function students(action: UiAction) {
  const result = await run(action)
  if (!result) return false
  if (result.credentials?.length) {
    resetting.value = action.type === 'student:reset-password'
    credentials.value = result.credentials
  }
  return true
}

async function addStudent(event: Event, classId: string) {
  const data = fields(event)
  const form = event.currentTarget as HTMLFormElement
  if (await students({
    type: 'student:create', classId, username: text(data, 'username').trim(), displayName: text(data, 'name').trim(),
  })) form.reset()
}

async function upload(event: Event, classId: string) {
  const csv = file(fields(event), 'file')
  const form = event.currentTarget as HTMLFormElement
  if (csv && await students({ type: 'student:batch', classId, file: csv })) form.reset()
}

function transfer(group: ClassDetail) {
  const destination = group.transferTargets.find(item => item.id === target.value)
  if (!destination || !checked.value.length) return
  const people = group.students.items.filter(row => checked.value.includes(row.id))
    .map(row => `${row.displayName}（${row.username}）`).join('、')
  confirm({ type: 'student:transfer', classId: group.classInfo.id, studentIds: checked.value, targetClassId: destination.id },
    `将 ${people} 从「${group.classInfo.name}」调至「${destination.text}」？${transferNote}`)
}

function confirm(action: UiAction, message: string) {
  if (window.confirm(message)) void students(action)
}
</script>

<template>
  <LiteNotice :notice="notice" :error="error" :issues="issues" />
  <section v-if="credentials.length" aria-labelledby="credentials-title">
    <h2 id="credentials-title">{{ resetting ? '已恢复初始密码' : '初始密码' }}</h2>
    <p>学生可直接登录，无需强制改密。初始密码相同，请提醒学生尽快自行修改。</p>
    <dl>
      <template v-for="entry in credentials" :key="entry.username">
        <dt>{{ entry.username }}</dt><dd><code>{{ entry.temporaryPassword }}</code></dd>
      </template>
    </dl>
    <button type="button" @click="credentials = []">完成</button>
  </section>
  <template v-if="'classInfo' in model">
    <h2>{{ model.classInfo.name }}</h2>
    <p>{{ model.classInfo.grade }} · {{ model.classInfo.memberCount }} 名学生{{ model.classInfo.archivedAt ? ' · 已归档' : '' }}</p>
    <SpreadsheetImport v-if="!model.classInfo.archivedAt" kind="students" :class-id="model.classInfo.id" lite />
    <template v-if="!model.classInfo.archivedAt">
      <details>
        <summary>编辑班级</summary>
        <form @submit.prevent="saveGroup($event, model.classInfo.id)">
          <p><label>班级名称<br><input required name="name" maxlength="100" :value="model.classInfo.name"></label></p>
          <p><label>年级（选填）<br><input name="grade" maxlength="60" :value="model.classInfo.grade"></label></p>
          <button :disabled="pending">保存班级</button>
        </form>
      </details>
      <details>
        <summary>添加学生</summary>
        <form @submit.prevent="addStudent($event, model.classInfo.id)">
          <p><label>学生账号<br><input required name="username" maxlength="100" autocomplete="off"></label></p>
          <p><label>学生昵称<br><input required name="name" maxlength="80"></label></p>
          <button :disabled="pending">创建学生</button>
        </form>
      </details>
      <details>
        <summary>导入 CSV</summary>
        <p>使用 UTF-8 编码，包含 username 和 displayName 两列。</p>
        <form @submit.prevent="upload($event, model.classInfo.id)">
          <p><label>学生名单 CSV<br><input type="file" required name="file" accept=".csv,text/csv"></label></p>
          <button :disabled="pending">导入学生</button>
        </form>
      </details>
      <p><button type="button" :disabled="pending"
        @click="confirm({ type: 'class:archive', classId: model.classInfo.id }, '归档这个班级？历史作业与成绩会保留，可在此取消归档。')">归档班级</button></p>
    </template>
    <button v-else type="button" :disabled="pending"
      @click="confirm({ type: 'class:restore', classId: model.classInfo.id }, '取消归档？可继续管理名单和发布作业，已停用账号仍保持停用。')">取消归档</button>
    <h2>学生名单</h2>
    <form @submit.prevent="find()">
      <label>搜索学生 <input v-model="search" type="search" placeholder="姓名或账号"></label>
      <button>搜索</button>
      <button v-if="applied" type="button" @click="find('')">清除筛选</button>
    </form>
    <template v-if="!model.classInfo.archivedAt && model.students.items.length">
      <form v-if="model.transferTargets.length" @submit.prevent="transfer(model)">
        <fieldset :disabled="pending">
          <legend>学生调班</legend>
          <label><input type="checkbox" :checked="all" :indeterminate="!!checked.length && !all" @change="selectPage"> 全选本页</label>
          <label>目标班级
            <select v-model="target" required>
              <option value="">请选择目标班级</option>
              <option v-for="item in model.transferTargets" :key="item.id" :value="item.id">{{ item.text }}</option>
            </select>
          </label>
          <button :disabled="!target || !checked.length">调班（{{ checked.length }}）</button>
        </fieldset>
      </form>
      <p v-else>需要调班时，请先在班级管理中新建或启用另一个班级。</p>
    </template>
    <ul v-if="model.students.items.length">
      <li v-for="student in model.students.items" :key="student.id">
        <label v-if="model.transferTargets.length">
          <input v-model="checked" type="checkbox" :aria-label="`选择 ${student.displayName}（${student.username}）`" :value="student.id"> 选择调班
        </label>
        <details v-if="!model.classInfo.archivedAt">
          <summary>{{ student.displayName }}（{{ student.username }}）{{ student.active ? '' : ' · 已停用' }}</summary>
          <button type="button" :disabled="pending"
            @click="confirm({ type: 'student:remove', classId: model.classInfo.id, studentId: student.id }, '将该学生移出本班？历史答卷会保留。')">移出班级</button>
          <template v-if="student.managed && student.active">
            <button type="button" :disabled="pending"
              @click="confirm({ type: 'student:reset-password', studentId: student.id }, '将该学生的密码重置为 123456？现有登录会失效，重新登录后无需强制改密。')">重置密码</button>
            <button type="button" :disabled="pending"
              @click="confirm({ type: 'student:deactivate', studentId: student.id }, '停用该学生账号？所有登录将失效，历史答卷会保留，可在此重新启用。')">停用账号</button>
          </template>
          <button v-if="student.canReactivate" type="button" :disabled="pending"
            @click="confirm({ type: 'student:reactivate', studentId: student.id }, `重新启用 ${student.username}？学生可用原密码重新登录。`)">重新启用</button>
          <p v-else-if="student.managed && !student.active">请联系学校管理员重新启用该账号。</p>
        </details>
        <template v-else>{{ student.displayName }}（{{ student.username }}）</template>
      </li>
    </ul>
    <p v-else>{{ applied ? '未找到匹配的学生。' : '班级暂无学生。' }}</p>
    <LitePagination :rows="model.students" />
  </template>
  <template v-else>
    <p><RouterLink :to="{ name: 'teacher-classes', query: recycled ? {} : { deleted: '1' } }">{{ recycled ? '返回班级管理' : '已删除班级' }}</RouterLink></p>
    <h2 v-if="recycled">已删除班级</h2>
    <details v-else>
      <summary>新建班级</summary>
      <form @submit.prevent="saveGroup($event)">
        <p><label>班级名称<br><input required name="name" maxlength="100"></label></p>
        <p><label>年级（选填）<br><input name="grade" maxlength="60"></label></p>
        <button :disabled="pending">保存班级</button>
      </form>
    </details>
    <SchoolImport v-if="!recycled" lite />
    <ul v-if="model.items.length">
      <li v-for="item in model.items" :key="item.id">
        <strong v-if="recycled">{{ item.name }}</strong>
        <RouterLink v-else :to="{ name: 'teacher-class', params: { id: item.id } }">{{ item.name }}</RouterLink>
        <span v-if="item.grade"> · {{ item.grade }}</span> — {{ item.memberCount }} 人<span v-if="item.archivedAt"> · 已归档</span>
        <button type="button" :disabled="pending" @click="confirm({ type: recycled ? 'class:recover' : 'class:delete', classId: item.id }, classChangeText(item))">{{ recycled ? '恢复班级' : '删除班级' }}</button>
      </li>
    </ul>
    <p v-else>{{ recycled ? '暂无已删除班级。' : '尚未创建班级。' }}</p>
    <LitePagination :rows="model" />
  </template>
</template>
