<script setup lang="ts">
import OfflineDraftSettings from '../../ui/components/OfflineDraftSettings.vue'
import { Monitor, Moon, RotateCcw, Sun } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useUiController } from '../../app/controller'
import { defaultAppearance, styledEngines, switchInterface } from '../../app/interfaceMode'
import type { Appearance } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useAppearance } from '../../stores/appearance'
import { useUiEngine } from '../../ui/engines'
import { engineNames, python, setPreferredEngine, type PythonEngine } from '../../ui/python'
import AppButton from '../../ui/components/AppButton.vue'
import AppFile from '../../ui/components/AppFile.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppOption from '../../ui/components/AppOption.vue'
import AppSegmented from '../../ui/components/AppSegmented.vue'
import AppSlider from '../../ui/components/AppSlider.vue'
import AppSwitch from '../../ui/components/AppSwitch.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import UserAvatar from '../../ui/components/UserAvatar.vue'
import PasswordForm from '../auth/PasswordForm.vue'
import NavigationOrder from './NavigationOrder.vue'
import ThemePalette from './ThemePalette.vue'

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

const modes = [
  { value: 'system', label: '跟随系统', icon: Monitor },
  { value: 'light', label: '浅色', icon: Sun },
  { value: 'dark', label: '深色', icon: Moon },
] as const
const paletteKey = ref(0)

function resetAppearance() {
  paletteKey.value++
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
  <div class="page-stack" :class="{ 'guest-settings': deviceOnly }">
    <PageHeading
      :title="deviceOnly ? '外观设置' : '个人与外观'"
      :back="deviceOnly ? { to: { name: viewer?.mustChangePassword ? 'change-password' : 'login' }, label: '返回登录' } : undefined"
    />
    <section id="appearance" class="surface-card stack appearance-panel" :key="deviceOnly ? 'device' : 'account'">
      <div class="section-heading">
        <h2>界面外观</h2>
        <AppButton size="xs" variant="text" :disabled="preferences.pending.value" @click="resetAppearance">
          <RotateCcw :size="15" aria-hidden="true" />恢复默认
        </AppButton>
      </div>
      <p class="muted theme-scope">{{ signedIn ? '实时预览，保存后在其他设备登录也会生效。' : '更改会自动保存在此浏览器，登录后使用账号设置。' }}</p>
      <div class="appearance-layout">
        <div class="stack">
          <fieldset class="section-stack">
            <legend class="app-field-label">界面引擎</legend>
            <div class="engine-options">
              <AppOption v-for="option in styledEngines" :key="option.value" class="engine-option" :data-engine="option.value"
                :label="option.label" :description="`${option.platform} · ${option.description}`" :selected="preferred.uiEngine === option.value"
                :busy="engine.loading === option.value" :disabled="preferences.pending.value" @click="update({ uiEngine: option.value })">
                <template v-if="engine.applied !== 'miuix'" #icon><span class="engine-preview" aria-hidden="true"><i /><i /><i /></span></template>
              </AppOption>
            </div>
          </fieldset>
          <fieldset class="section-stack mode-options">
            <legend class="app-field-label">颜色模式</legend>
            <div v-if="engine.applied === 'miuix'" class="engine-options">
              <AppOption v-for="mode in modes" :key="mode.value" class="engine-option" :label="mode.label"
                :selected="preferred.colorMode === mode.value" @click="update({ colorMode: mode.value })">
                <template #icon><component :is="mode.icon" :size="21" aria-hidden="true" /></template>
              </AppOption>
            </div>
            <AppSegmented v-else :model-value="preferred.colorMode" :options="modes" label="颜色模式"
              @update:model-value="update({ colorMode: $event })" />
          </fieldset>
        </div>
        <div class="stack">
          <AppSwitch :model-value="preferred.pureBlack" label="深色时使用纯黑背景"
            @update:model-value="update({ pureBlack: $event })" />
          <AppSwitch v-if="engine.applied === 'miuix'" :model-value="preferred.miuixMonet" label="动态配色"
            @update:model-value="update({ miuixMonet: $event })" />
          <AppSlider label="界面字号" :min="90" :max="125" :step="5" :display="preferred.fontScale + '%'"
            :model-value="preferred.fontScale" @update:model-value="update({ fontScale: $event })" />
          <AppSwitch :model-value="preferred.animations" label="显示界面动画" @update:model-value="update({ animations: $event })" />
        </div>
        <ThemePalette v-if="engine.applied === 'md3e' || preferred.miuixMonet" :key="paletteKey"
          :value="preferred" :dark="theme.colorMode === 'dark'" @change="update" />
      </div>
      <div class="appearance-actions">
        <form v-if="signedIn" class="button-row" @submit.prevent="preferences.run({ type: 'profile:appearance', appearance: { ...theme.active } })">
          <AppNotice :error="preferences.error.value" :notice="preferences.notice.value" />
          <div><AppButton type="submit" :loading="preferences.pending.value">保存外观设置</AppButton></div>
        </form>
        <div><AppButton variant="text" :disabled="preferences.pending.value" @click="update({ uiEngine: 'html' })">切换到极简 HTML</AppButton></div>
      </div>
    </section>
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
.guest-settings .settings-grid { grid-template-columns: minmax(0, 1fr); }
.profile-summary { display: flex; gap: .8rem; align-items: center; }
.profile-summary :deep(.user-avatar) { width: 58px; height: 58px; font-size: 1.25rem; }
.theme-scope { font-size: .84rem; }
.appearance-panel { container: appearance / inline-size; }
.appearance-actions { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .6rem; }
.appearance-layout { display: grid; gap: 1.15rem; grid-template-columns: minmax(0, 1fr); align-items: start; }
@container appearance (min-width: 760px) {
  .appearance-layout { grid-template-columns: minmax(0, 1fr) minmax(0, 1.12fr); gap: 1.5rem 2.25rem; grid-template-rows: auto 1fr; }
  .appearance-layout > .palette-editor { grid-area: 1 / 2 / 3 / 3; }
  .appearance-layout:has(.palette-editor) > .stack:nth-child(2) { grid-area: 2 / 1; }
  .appearance-layout > .stack { gap: 1.4rem; }
  .appearance-actions { padding-top: .8rem; border-top: 1px solid var(--app-border); }
}
.engine-options { display: grid; grid-template-columns: minmax(0, 1fr); gap: .5rem; padding-top: .4rem; }
.engine-option {
  display: flex; align-items: center; gap: .8rem; width: 100%; padding: .6rem .8rem; min-height: 60px; text-align: left;
  border: 1px solid var(--app-border); border-radius: var(--app-radius-row); color: var(--app-on-surface);
}
.md3-option[aria-pressed="true"] { border-color: var(--app-primary); background: var(--app-primary-container); color: var(--app-on-primary-container); }
@container appearance (width < 364px) {
  .engine-option { padding: .6rem; gap: .55rem; }
  .engine-preview { display: none; }
}
/* A thumbnail of each engine's shapes: card, control and navigation. */
.engine-preview {
  position: relative; flex: none; width: 46px; height: 40px; border-radius: 11px; overflow: hidden;
  background: #f2f0f7;
}
.engine-preview i { position: absolute; display: block; }
.engine-preview i:nth-child(1) { inset: 6px 6px auto; height: 13px; border-radius: 5px; background: #fff; }
.engine-preview i:nth-child(2) { left: 6px; bottom: 6px; width: 18px; height: 9px; border-radius: 9px; background: #5c4496; }
.engine-preview i:nth-child(3) { right: 6px; bottom: 6px; width: 12px; height: 9px; border-radius: 9px; background: #e9dfff; }
[data-engine="miuix"] .engine-preview { background: #f7f7f7; }
[data-engine="miuix"] .engine-preview i:nth-child(2) { border-radius: 4px; background: #3482ff; }
[data-engine="miuix"] .engine-preview i:nth-child(3) { border-radius: 4px; background: #ebebeb; }
.python-badge { white-space: nowrap; margin-left: .3rem; padding: .05rem .45rem; border-radius: 999px; background: var(--app-primary-container); color: var(--app-on-primary-container); font-size: .72rem; font-weight: 650; vertical-align: middle; }
@media (max-width: 980px) { .settings-grid { grid-template-columns: minmax(0, 1fr); } }
</style>
