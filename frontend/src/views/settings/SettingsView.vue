<script setup lang="ts">
import OfflineDraftSettings from '../../ui/components/OfflineDraftSettings.vue'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useUiController } from '../../app/controller'
import { defaultAppearance, switchInterface } from '../../app/interfaceMode'
import type { Appearance } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useAppearance } from '../../stores/appearance'
import { useUiEngine } from '../../ui/engines'
import { engineNames, python, setPreferredEngine, type PythonEngine } from '../../ui/python'
import AppButton from '../../ui/components/AppButton.vue'
import AppFile from '../../ui/components/AppFile.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppOption from '../../ui/components/AppOption.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import UserAvatar from '../../ui/components/UserAvatar.vue'
import PasswordForm from '../auth/PasswordForm.vue'
import NavigationOrder from './NavigationOrder.vue'
import { usePalette } from './palette'
import MaterialAppearance from '../../ui/engines/md3e/AppearancePanel.vue'
import MiuixAppearance from '../../ui/engines/miuix/AppearancePanel.vue'

const controller = useUiController()
const { viewer } = controller
const route = useRoute()
const deviceOnly = computed(() => route.name === 'appearance')
const signedIn = computed(() => Boolean(viewer.value && !deviceOnly.value))
const theme = useAppearance()
const pythonEngines: { value: PythonEngine; badge: string; description: string }[] = [
  { value: 'micropython', badge: '默认', description: '约 0.5 MB，几乎即开即用，支持 Python 3 语法和常用内置函数。' },
  { value: 'pyodide', badge: '完整', description: '完整的 CPython 与标准库。首次使用需下载约 13 MB，之后由浏览器缓存。' },
]
const engine = useUiEngine()
const displayName = ref('')
const avatar = ref<File | null>(null)
const avatarInput = ref(0)
const profile = useOperation()
const preferences = useOperation()
const { pending, error, notice, run } = profile
const preferred = computed(() => deviceOnly.value ? theme.device : theme.active)

watch(() => viewer.value?.displayName, name => { displayName.value = name ?? '' }, { immediate: true })

const palette = usePalette(preferred, () => theme.colorMode === 'dark', update)

function resetAppearance() {
  palette.reset()
  void update(defaultAppearance)
}

async function update(change: Partial<Appearance>) {
  preferences.clear()
  const appearance = { ...preferred.value, ...change }
  if (change.uiEngine === 'html') {
    if (signedIn.value && !await preferences.run({ type: 'profile:appearance', appearance })) return
    if (!signedIn.value) theme.update(appearance, false)
    switchInterface(controller, route.fullPath, 'html')
    return
  }
  theme.update(appearance, signedIn.value)
}

function saveProfile() {
  void run({ type: 'profile:save', displayName: displayName.value.trim() })
}

async function saveAvatar() {
  if (avatar.value && await run({ type: 'profile:avatar', file: avatar.value })) {
    avatar.value = null
    avatarInput.value += 1
  }
}
</script>

<template>
  <div class="page-stack settings-page" :class="{ 'guest-settings': deviceOnly, 'mx-settings': engine.applied === 'miuix' }">
    <PageHeading
      :title="deviceOnly ? '外观设置' : '个人与外观'"
      :back="deviceOnly ? { to: { name: viewer?.mustChangePassword ? 'change-password' : 'login' }, label: '返回登录' } : undefined"
    />
    <component :is="engine.applied === 'miuix' ? MiuixAppearance : MaterialAppearance"
      :preferred="preferred" :palette="palette" :signed-in="signedIn" :pending="preferences.pending.value"
      @change="update" @reset="resetAppearance" @save="preferences.run({ type: 'profile:appearance', appearance: { ...theme.active } })">
      <AppNotice :error="preferences.error.value" :notice="preferences.notice.value" />
    </component>
    <div class="settings-grid">
      <div v-if="signedIn" class="settings-column">
        <section v-if="signedIn && viewer" class="surface-card stack">
          <h2>个人资料</h2>
          <div class="profile-summary">
            <UserAvatar :name="viewer.displayName" :url="viewer.avatarUrl" />
            <div><strong>{{ viewer.displayName }}</strong><p class="muted">{{ viewer.username }}</p></div>
          </div>
          <form class="stack" @submit.prevent="saveProfile">
            <AppTextField v-model="displayName" label="昵称" required maxlength="80" :disabled="pending" />
            <div><AppButton type="submit" :loading="pending">保存昵称</AppButton></div>
          </form>
          <form class="stack" @submit.prevent="saveAvatar">
            <AppFile :key="avatarInput" v-model="avatar" label="更换头像" accept="image/png,image/jpeg,image/webp"
              hint="PNG、JPEG 或 WebP" :disabled="pending" required />
            <div><AppButton variant="outlined" type="submit" :disabled="!avatar" :loading="pending">上传头像</AppButton></div>
          </form>
          <AppNotice :error="error" :notice="notice" />
        </section>
        <section v-if="signedIn" class="surface-card stack">
          <h2>修改密码</h2>
          <PasswordForm />
        </section>
      </div>
      <div class="settings-column">
        <section class="surface-card stack python-panel" aria-labelledby="python-title">
          <h2 id="python-title">Python 运行环境</h2>
          <p class="muted">编程题里的「运行」在本机浏览器中执行，只影响自己试运行，不影响评分。本设置保存在这台设备上。</p>
          <div class="engine-options">
            <AppOption v-for="option in pythonEngines" :key="option.value" class="engine-option" :label="engineNames[option.value]"
              :description="option.description" :selected="python.preferred === option.value" @click="setPreferredEngine(option.value)">
              <template #label>{{ engineNames[option.value] }} <small class="python-badge">{{ option.badge }}</small></template>
            </AppOption>
          </div>
        </section>
        <OfflineDraftSettings v-if="signedIn && viewer?.role === 'student'" :viewer="viewer" :button="AppButton" />
        <NavigationOrder v-if="signedIn && viewer" :viewer="viewer" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.guest-settings { max-width: 1080px; padding: clamp(20px, 4vw, 44px) clamp(12px, 3vw, 32px); margin: auto; }
.settings-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; align-items: start; }
.settings-column { display: grid; grid-template-columns: minmax(0, 1fr); gap: 1rem; min-width: 0; }
.mx-settings { max-width: 880px; margin-inline: auto; }
.mx-settings .settings-grid, .guest-settings .settings-grid { grid-template-columns: minmax(0, 1fr); }
.profile-summary { display: flex; gap: .8rem; align-items: center; }
.profile-summary :deep(.user-avatar) { width: 58px; height: 58px; font-size: 1.25rem; }
.engine-options { display: grid; grid-template-columns: minmax(0, 1fr); gap: .5rem; padding-top: .4rem; }
.engine-option {
  display: flex; align-items: center; gap: .8rem; width: 100%; padding: .6rem .8rem; min-height: 60px; text-align: left;
  border: 1px solid var(--app-border); border-radius: var(--app-radius-row); color: var(--app-on-surface);
}
.md3-option[aria-pressed="true"] { border-color: var(--app-primary); background: var(--app-primary-container); color: var(--app-on-primary-container); }
.python-badge { white-space: nowrap; margin-left: .3rem; padding: .05rem .45rem; border-radius: 999px; background: var(--app-primary-container); color: var(--app-on-primary-container); font-size: .72rem; font-weight: 650; vertical-align: middle; }
@media (max-width: 980px) { .settings-grid { grid-template-columns: minmax(0, 1fr); } }
</style>
