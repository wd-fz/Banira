<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useUiController } from '../app/controller'
import { htmlResourceUrl } from '../app/htmlBridge'
import type { HtmlResource } from '../app/models'

const props = defineProps<{ id: string; resource?: HtmlResource; title: string; canRetry?: boolean }>()
defineEmits<{ retry: [] }>()
const controller = useUiController()
const frame = ref<HTMLIFrameElement | null>(null)
const src = computed(() => props.resource && !['error', 'unavailable'].includes(props.resource.status)
  ? htmlResourceUrl(props.resource.url) : undefined)

function availableWidth() { return Math.max(1, Math.min(760, document.documentElement.clientWidth - 24)) }
const width = ref(availableWidth())
function resize() { width.value = availableWidth() }
window.addEventListener('resize', resize)
watch(frame, element => controller.setFrame?.(props.id, element), { flush: 'post' })
onBeforeUnmount(() => {
  controller.setFrame?.(props.id, null)
  window.removeEventListener('resize', resize)
})
</script>

<template>
  <section>
    <h2>HTML 交互作业</h2>
    <p v-if="src && resource?.status === 'loading'" role="status">正在连接作业界面…</p>
    <iframe v-if="src" :key="src" ref="frame" :src="src" :title="title" :width="width" height="420"
      sandbox="allow-scripts" referrerpolicy="no-referrer" allow="camera 'none'; microphone 'none'; geolocation 'none'; payment 'none'" />
    <template v-else>
      <p role="alert">{{ resource?.message ?? '暂时无法加载 HTML 作业资源。' }}</p>
      <button v-if="canRetry" type="button" @click="$emit('retry')">重新加载作业</button>
    </template>
  </section>
</template>
