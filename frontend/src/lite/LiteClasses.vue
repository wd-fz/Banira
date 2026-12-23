<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import type { TemporaryCredential, UiAction } from '../app/controller'
import type { ClassDetail, ClassSummary, ListPage } from '../app/models'
import { useOperation } from '../app/useOperation'
import { fields, file, text } from './form'
import LiteNotice from './LiteNotice.vue'
import LitePagination from './LitePagination.vue'
import SchoolImport from '../views/teacher/SchoolImport.vue'
import SpreadsheetImport from '../views/teacher/SpreadsheetImport.vue'

defineProps<{ model: ClassDetail | ListPage<ClassSummary> }>()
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
          <p><label>班级名称<br><input required name="name" maxlength="80" :value="model.classInfo.name"></label></p>
          <p><label>年级（选填）<br><input name="grade" maxlength="80" :value="model.classInfo.grade"></label></p>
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
    <ul v-if="model.students.items.length">
      <li v-for="student in model.students.items" :key="student.id">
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
    <p v-else>班级暂无学生。</p>
    <LitePagination :rows="model.students" />
  </template>
  <template v-else>
    <details>
      <summary>新建班级</summary>
      <form @submit.prevent="saveGroup($event)">
        <p><label>班级名称<br><input required name="name" maxlength="80"></label></p>
        <p><label>年级（选填）<br><input name="grade" maxlength="80"></label></p>
        <button :disabled="pending">保存班级</button>
      </form>
    </details>
    <SchoolImport lite />
    <ul v-if="model.items.length">
      <li v-for="item in model.items" :key="item.id">
        <RouterLink :to="{ name: 'teacher-class', params: { id: item.id } }">{{ item.name }}</RouterLink>
        <span v-if="item.grade"> · {{ item.grade }}</span> — {{ item.memberCount }} 人<span v-if="item.archivedAt"> · 已归档</span>
      </li>
    </ul>
    <p v-else>尚未创建班级。</p>
    <LitePagination :rows="model" />
  </template>
</template>
