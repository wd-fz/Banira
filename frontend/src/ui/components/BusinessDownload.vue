<script setup lang="ts">
import { ref } from 'vue'
import { useUiController } from '../../app/controller'

const props = defineProps<{ path: string }>()
const controller = useUiController()
const failure = ref<string>()
const pending = ref(false)

async function start(event: MouseEvent) {
  if (!controller.operations || !controller.download) return
  event.preventDefault()
  if (pending.value) return
  pending.value = true
  failure.value = await controller.download(props.path)
  pending.value = false
}
</script>

<template>
  <a :href="'/api/v1' + path" :aria-busy="pending || undefined" @click="start"><slot /></a>
  <span v-if="failure" role="alert">{{ failure }}</span>
</template>
