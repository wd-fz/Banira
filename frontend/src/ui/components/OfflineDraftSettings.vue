<script setup lang="ts">
import { ref, watchEffect, type Component } from 'vue'
import { clearPersonalDrafts, personalDrafts, setPersonalDrafts } from '../../app/draftPersistence'
import type { Viewer } from '../../app/models'

const props = defineProps<{ viewer: Viewer; button?: Component }>()
const optedIn = ref(false)
const error = ref('')
const notice = ref('')
const pending = ref(false)
watchEffect(() => { optedIn.value = personalDrafts(props.viewer.id) })

async function toggle(event: Event) {
  const input = event.target as HTMLInputElement
  const next = input.checked
  pending.value = true
  error.value = ''
  notice.value = ''
  try {
    await setPersonalDrafts(props.viewer.id, next)
    optedIn.value = next
  } catch {
    input.checked = optedIn.value
    error.value = '浏览器无法更新本地草稿设置。'
  } finally { pending.value = false }
}

async function clear() {
  error.value = ''
  try {
    await clearPersonalDrafts(props.viewer.id)
    notice.value = '已清除个人设备草稿。'
  } catch { error.value = '无法清除本地草稿。' }
}
</script>
<template>
  <section class="surface-card stack">
    <h2>断网草稿</h2>
    <p>共享设备默认只在当前窗口保留未同步的草稿。</p>
    <template v-if="viewer.personalDraftsAllowed">
      <label><input type="checkbox" :checked="optedIn" :disabled="pending" @change="toggle"> 在这台个人设备上保留草稿</label>
      <p>个人设备草稿最多保留 8 小时，重新登录同一账号后可恢复。请在共享电脑上保持关闭。</p>
    </template>
    <div><component :is="button ?? 'button'" type="button" variant="outlined" :disabled="pending" @click="clear">清除个人设备草稿</component></div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
  </section>
</template>
