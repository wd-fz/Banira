<script setup lang="ts">
import TeacherMcp from '../ui/components/TeacherMcp.vue'
import OfflineDraftSettings from '../ui/components/OfflineDraftSettings.vue'
import { computed, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useUiController } from '../app/controller'
import { engines, readDeviceAppearance, saveDeviceAppearance, switchInterface } from '../app/interfaceMode'
import type { ColorMode, UiEngine } from '../app/models'
import { useOperation } from '../app/useOperation'
import { fields, file, text } from './form'
import LiteNotice from './LiteNotice.vue'

const controller = useUiController()
const { viewer } = controller
const route = useRoute()
const appearance = computed(() => viewer.value?.appearance ?? readDeviceAppearance())
const canSaveAccount = computed(() => Boolean(viewer.value && !viewer.value.mustChangePassword))
const demo = Boolean(controller.transferDemo)
const { run, pending, error, notice, issues } = useOperation(controller)
const mismatch = ref('')

async function login(event: Event) {
  const data = fields(event)
  await run({ type: 'login', username: text(data, 'username'), password: text(data, 'password') })
}

async function password(event: Event) {
  const data = fields(event)
  const newPassword = text(data, 'new')
  mismatch.value = newPassword === text(data, 'repeat') ? '' : '两次输入的新密码不一致。'
  if (mismatch.value) return
  const form = event.currentTarget as HTMLFormElement
  if (await run({ type: 'profile:password', currentPassword: text(data, 'current'), newPassword })) form.reset()
}

async function selectInterface(event: Event) {
  const data = fields(event)
  const uiEngine = text(data, 'engine') as UiEngine
  const colorMode = text(data, 'colorMode') as ColorMode
  const next = { ...appearance.value, uiEngine, colorMode }
  if (canSaveAccount.value && !await run({ type: 'profile:appearance', appearance: next })) return
  if (!canSaveAccount.value || demo) saveDeviceAppearance(next)
  if (uiEngine !== 'html') switchInterface(controller, route.fullPath, uiEngine)
  else if (!canSaveAccount.value) location.reload()
}

function profile(event: Event) {
  void run({ type: 'profile:save', displayName: text(fields(event), 'name').trim() })
}

async function avatar(event: Event) {
  const image = file(fields(event), 'avatar')
  const form = event.currentTarget as HTMLFormElement
  if (image && await run({ type: 'profile:avatar', file: image })) form.reset()
}
</script>

<template>
  <form v-if="route.name === 'login'" method="post" @submit.prevent="login">
    <p><label>账号<br><input name="username" autocomplete="username" maxlength="100" required></label></p>
    <p><label>密码<br><input name="password" type="password" autocomplete="current-password" maxlength="256" required></label></p>
    <button :disabled="pending">登录</button>
    <p><RouterLink :to="{ name: 'appearance' }">外观设置</RouterLink></p>
  </form>
  <template v-if="route.name === 'settings' || route.name === 'appearance'">
    <TeacherMcp v-if="route.name === 'settings' && viewer?.role === 'teacher' && controller.mcp" :key="viewer.id" :client="controller.mcp" />
    <OfflineDraftSettings v-if="route.name === 'settings' && viewer?.role === 'student'" :viewer="viewer" />
    <form @submit.prevent="selectInterface">
      <p>
        <label>界面引擎<br>
          <select name="engine">
            <option v-for="engine in engines" :key="engine.value" :value="engine.value" :selected="engine.value === 'html'">{{ engine.label }}</option>
          </select>
        </label>
      </p>
      <p>
        <label>颜色模式<br>
          <select name="colorMode" :value="appearance.colorMode">
            <option value="system">跟随系统</option>
            <option value="light">浅色</option>
            <option value="dark">深色</option>
          </select>
        </label>
      </p>
      <button :disabled="pending">保存外观设置</button>
    </form>
    <p v-if="route.name === 'appearance'">
      <RouterLink :to="{ name: viewer?.mustChangePassword ? 'change-password' : 'login' }">返回登录</RouterLink>
    </p>
    <template v-else-if="viewer && !demo">
      <h2>个人资料</h2>
      <p>账号 {{ viewer.username }}</p>
      <form @submit.prevent="profile">
        <p><label>昵称<br><input name="name" :value="viewer.displayName" maxlength="80" required></label></p>
        <button :disabled="pending">保存昵称</button>
      </form>
      <form @submit.prevent="avatar">
        <p><label>更换头像<br><input name="avatar" type="file" accept="image/png,image/jpeg,image/webp" required></label></p>
        <button :disabled="pending">上传头像</button>
      </form>
    </template>
  </template>
  <template v-if="route.name === 'change-password' || (route.name === 'settings' && !demo)">
    <h2 v-if="route.name === 'settings'">修改密码</h2>
    <form method="post" @submit.prevent="password">
      <p><label>{{ route.name === 'change-password' ? '初始密码' : '当前密码' }}<br>
        <input name="current" type="password" autocomplete="current-password" maxlength="256" required>
      </label></p>
      <p>新密码请输入 4 至 256 个字符，不能全为空白。建议使用较长的独立密码。</p>
      <p><label>新密码<br><input name="new" type="password" autocomplete="new-password" minlength="4" maxlength="256" required></label></p>
      <p><label>确认新密码<br><input name="repeat" type="password" autocomplete="new-password" maxlength="256" required @input="mismatch = ''"></label></p>
      <button :disabled="pending">保存新密码</button>
    </form>
  </template>
  <LiteNotice :error="mismatch || error" :notice="notice" :issues="issues" />
</template>
