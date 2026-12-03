<script setup lang="ts">
import { Check, LoaderCircle, Monitor, Moon, Sun } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useUiController } from '../../app/controller'
import { switchInterface } from '../../app/interfaceMode'
import type { Accent, Appearance, ColorMode, Material, UiEngine } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useAppearance } from '../../stores/appearance'
import { engineInfo, engines, useUiEngine } from '../../ui/engines'
import { liquid } from '../../ui/liquid'
import { engineNames, python, setPreferredEngine, type PythonEngine } from '../../ui/python'
import AppButton from '../../ui/components/AppButton.vue'
import AppFile from '../../ui/components/AppFile.vue'
import AppNotice from '../../ui/components/AppNotice.vue'
import AppOption from '../../ui/components/AppOption.vue'
import AppSwitch from '../../ui/components/AppSwitch.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import PageHeading from '../../ui/components/PageHeading.vue'
import UserAvatar from '../../ui/components/UserAvatar.vue'
import PasswordForm from '../auth/PasswordForm.vue'
import NavigationOrder from './NavigationOrder.vue'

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
const materials = [
  { value: 'frost', label: '毛玻璃', badge: '默认', description: '标准材质：磨砂、通透，耗电与性能开销最小。' },
  { value: 'liquid', label: 'Liquid Glass', badge: '升级', description: 'LiquidUI 液态玻璃：边缘折射与受光，按压时随手指形变。首次开启时下载，较耗性能。' },
] as const
const accents = [
  { value: 'violet', label: '鸢尾紫', swatch: '#7256b2' },
  { value: 'teal', label: '薄荷绿', swatch: '#277a66' },
  { value: 'blue', label: '海盐蓝', swatch: '#3e6faf' },
] as const
const animations = computed({ get: () => preferred.value.animations, set: (value: boolean) => update({ animations: value }) })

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
    <div class="settings-grid">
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
      <section id="appearance" class="surface-card stack appearance-panel" :key="deviceOnly ? 'device' : 'account'">
        <div class="section-heading"><h2>界面外观</h2><span class="theme-label">{{ engineInfo(engine.applied).label }}</span></div>
        <fieldset class="section-stack">
          <legend class="app-field-label">界面引擎</legend>
          <div class="engine-options">
            <AppOption v-for="option in engines" :key="option.value" class="engine-option" :data-engine="option.value"
              :label="option.label" :description="`${option.platform} · ${option.description}`" :selected="preferred.uiEngine === option.value"
              :busy="engine.loading === option.value" :disabled="preferences.pending.value" @click="update({ uiEngine: option.value })">
              <template v-if="engine.applied !== 'miuix'" #icon><span class="engine-preview" aria-hidden="true"><i /><i /><i /></span></template>
            </AppOption>
          </div>
        </fieldset>
        <fieldset v-if="preferred.uiEngine === 'konsta'" class="section-stack">
          <legend class="app-field-label">材质</legend>
          <div class="engine-options">
            <button v-for="option in materials" :key="option.value" type="button" class="engine-option"
              :data-material-option="option.value" :aria-pressed="preferred.material === option.value"
              :aria-busy="(option.value === 'liquid' && liquid.loading) || undefined"
              @click="update({ material: option.value as Material })">
              <span class="material-preview" :data-kind="option.value" aria-hidden="true" />
              <span class="engine-copy">
                <strong>{{ option.label }} <small class="material-badge">{{ option.badge }}</small></strong>
                <small>{{ option.description }}</small>
              </span>
              <LoaderCircle v-if="option.value === 'liquid' && liquid.loading" class="engine-state spin" :size="18" aria-hidden="true" />
              <Check v-else-if="preferred.material === option.value" class="engine-state" :size="18" aria-hidden="true" />
            </button>
          </div>
        </fieldset>
        <fieldset class="section-stack">
          <legend class="app-field-label">颜色模式</legend>
          <div v-if="engine.applied === 'miuix'" class="engine-options">
            <AppOption v-for="mode in modes" :key="mode.value" class="engine-option" :label="mode.label"
              :selected="preferred.colorMode === mode.value" @click="update({ colorMode: mode.value })">
              <template #icon><component :is="mode.icon" :size="21" aria-hidden="true" /></template>
            </AppOption>
          </div>
          <div v-else class="appearance-options">
            <button v-for="mode in modes" :key="mode.value" type="button"
              :aria-pressed="preferred.colorMode === mode.value" @click="update({ colorMode: mode.value as ColorMode })">
              <component :is="mode.icon" :size="21" aria-hidden="true" />{{ mode.label }}
            </button>
          </div>
        </fieldset>
        <fieldset v-if="preferred.uiEngine !== 'miuix'" class="section-stack">
          <legend class="app-field-label">主题色</legend>
          <div class="appearance-options">
            <button v-for="option in accents" :key="option.value" type="button"
              :aria-pressed="preferred.accent === option.value" @click="update({ accent: option.value as Accent })">
              <span class="color-swatch" :style="{ background: option.swatch }">
                <Check v-if="preferred.accent === option.value" :size="15" aria-hidden="true" />
              </span>
              {{ option.label }}
            </button>
          </div>
        </fieldset>
        <AppSwitch v-model="animations" label="显示界面动画" />
        <form v-if="signedIn" class="stack" @submit.prevent="preferences.run({ type: 'profile:appearance', appearance: { ...theme.active } })">
          <AppNotice :error="preferences.error.value" :notice="preferences.notice.value" />
          <div><AppButton type="submit" :loading="preferences.pending.value">保存外观设置</AppButton></div>
        </form>
      </section>
      <section class="surface-card stack python-panel" aria-labelledby="python-title">
        <h2 id="python-title">Python 运行环境</h2>
        <p class="muted">编程题里的「运行」在本机浏览器中执行，只影响自己试运行，不影响评分。本设置保存在这台设备上。</p>
        <div class="engine-options">
          <AppOption v-for="option in pythonEngines" :key="option.value" class="engine-option" :label="engineNames[option.value]"
            :description="option.description" :selected="python.preferred === option.value" @click="setPreferredEngine(option.value)">
            <template #label>{{ engineNames[option.value] }} <small class="material-badge">{{ option.badge }}</small></template>
          </AppOption>
        </div>
      </section>
      <section v-if="signedIn" class="surface-card stack">
        <h2>修改密码</h2>
        <PasswordForm />
      </section>
      <NavigationOrder v-if="signedIn && viewer" :viewer="viewer" />
    </div>
  </div>
</template>

<style scoped>
.guest-settings { max-width: 700px; padding: 40px 20px; margin: auto; }
.settings-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; align-items: start; }
.guest-settings .settings-grid { grid-template-columns: 1fr; }
.profile-summary { display: flex; gap: .8rem; align-items: center; }
.profile-summary :deep(.user-avatar) { width: 58px; height: 58px; font-size: 1.25rem; }
.theme-label { font-size: .84rem; font-weight: 650; color: var(--app-primary); }
.appearance-options { display: flex; flex-wrap: wrap; gap: .45rem; padding-top: .4rem; }
.appearance-options button {
  display: inline-flex; align-items: center; gap: .4rem; padding: .42rem .64rem; min-height: 42px;
  border: 1px solid var(--app-border); border-radius: 13px; color: var(--app-muted); font-size: .9rem; font-weight: 650;
}
.appearance-options button[aria-pressed="true"] { border-color: var(--app-primary); background: var(--app-primary-container); color: var(--app-on-primary-container); }
.engine-options { display: grid; gap: .5rem; padding-top: .4rem; }
.engine-option {
  display: flex; align-items: center; gap: .8rem; width: 100%; padding: .6rem .8rem; min-height: 60px; text-align: left;
  border: 1px solid var(--app-border); border-radius: 16px; color: var(--app-on-surface);
}
.engine-option[aria-pressed="true"] { border-color: var(--app-primary); background: var(--app-primary-container); color: var(--app-on-primary-container); }
.engine-copy { display: grid; min-width: 0; flex: 1; }
.engine-copy strong { font-size: .95rem; }
.engine-copy small { font-size: .8rem; opacity: .78; }
.engine-state { flex: none; color: var(--app-primary); }
.spin { animation: banira-spin .8s linear infinite; }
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
[data-engine="konsta"] .engine-preview { background: linear-gradient(135deg, #c7c6ff, #ffd0dc 60%, #bde7ff); }
[data-engine="konsta"] .engine-preview i:nth-child(1) { background: #ffffffb3; box-shadow: inset 0 0 0 .5px #fff; }
[data-engine="konsta"] .engine-preview i:nth-child(2) { width: 34px; left: 6px; background: #ffffff99; box-shadow: inset 1px 1px 0 #fff; }
[data-engine="konsta"] .engine-preview i:nth-child(3) { right: 8px; width: 8px; height: 5px; bottom: 8px; background: #5856d6; }
.material-badge { margin-left: .3rem; padding: .05rem .45rem; border-radius: 999px; background: var(--app-primary-container); color: var(--app-on-primary-container); font-size: .72rem; font-weight: 650; vertical-align: middle; }
.material-preview {
  position: relative; flex: none; width: 46px; height: 40px; border-radius: 11px; overflow: hidden;
  background: linear-gradient(135deg, #8f8dff, #ff9ec7 55%, #7fd3ff);
}
.material-preview::after { content: ''; position: absolute; inset: 9px 7px; border-radius: 999px; }
.material-preview[data-kind="frost"]::after { background: #ffffffa6; backdrop-filter: blur(6px); }
.material-preview[data-kind="liquid"]::after {
  background: #ffffff38; backdrop-filter: blur(1px) saturate(1.8);
  box-shadow: inset 1.5px 1.5px 0 -.5px #fff, inset -1px -1px 0 -.5px #ffffff99, 0 3px 8px #0003;
}
.color-swatch { display: grid; place-items: center; width: 21px; height: 21px; border-radius: 50%; color: white; }
@media (max-width: 980px) { .settings-grid { grid-template-columns: 1fr; } }
</style>
