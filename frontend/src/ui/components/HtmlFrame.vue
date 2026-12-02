<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { CodeXml } from '@lucide/vue'
import type { HtmlResource } from '../../app/models'
import AppButton from './AppButton.vue'
import AppNotice from './AppNotice.vue'

const props = defineProps<{ resource?: HtmlResource; title: string; canRetry?: boolean; busy?: boolean }>()
const emit = defineEmits<{ retry: []; frame: [frame: HTMLIFrameElement | null] }>()
const frame = ref<HTMLIFrameElement | null>(null)

const src = computed(() => {
  if (!props.resource?.url || ['error', 'unavailable'].includes(props.resource.status)) return
  try {
    const candidate = new URL(props.resource.url)
    if (!['https:', 'http:'].includes(candidate.protocol) || candidate.username || candidate.password) return
    if (candidate.hostname === window.location.hostname) return
    return candidate.href
  } catch {
    return
  }
})

watch(frame, element => emit('frame', element), { flush: 'post' })
onBeforeUnmount(() => emit('frame', null))
</script>

<template>
  <div class="surface-card stack html-panel">
    <div v-if="src" class="section-heading">
      <h2><CodeXml :size="19" aria-hidden="true" /> HTML 交互作业</h2>
      <p v-if="resource?.status === 'loading'" role="status" class="muted">正在连接作业界面…</p>
    </div>
    <iframe
      v-if="src"
      :key="src"
      ref="frame"
      :src="src"
      :title="title"
      sandbox="allow-scripts"
      referrerpolicy="no-referrer"
      allow="camera 'none'; microphone 'none'; geolocation 'none'; payment 'none'"
    />
    <AppNotice v-else :error="resource?.message || '暂时无法加载 HTML 作业资源。'" />
    <div v-if="!src && canRetry"><AppButton variant="outlined" :loading="busy" @click="emit('retry')">重新加载作业</AppButton></div>
  </div>
</template>

<style scoped>
.html-panel h2 { display: flex; align-items: center; gap: .5rem; }
.html-panel iframe { width: 100%; min-height: min(60vh, 530px); border: 1px solid var(--app-border); border-radius: 18px; background: var(--app-paper); }
</style>
