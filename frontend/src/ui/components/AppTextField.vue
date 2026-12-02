<script setup lang="ts">
import { Eye, EyeOff } from '@lucide/vue'
import { computed, ref, useId } from 'vue'

defineOptions({ inheritAttrs: false })

const props = withDefaults(defineProps<{
  label: string
  type?: 'text' | 'password' | 'number' | 'datetime-local' | 'date'
  hint?: string
  error?: string
  multiline?: boolean
  rows?: number
}>(), { type: 'text', rows: 4 })
const model = defineModel<string>({ required: true })
const id = useId()
const reveal = ref(false)
const description = computed(() => props.error || props.hint ? `${id}-description` : undefined)
</script>

<template>
  <div class="app-field" :data-invalid="Boolean(error)">
    <label :for="id" class="app-field-label">{{ label }}</label>
    <textarea
      v-if="multiline"
      v-bind="$attrs"
      :id="id"
      v-model="model"
      :rows="rows"
      :aria-describedby="description"
      :aria-invalid="Boolean(error) || undefined"
    />
    <div v-else class="app-input-wrap">
      <input
        v-bind="$attrs"
        :id="id"
        :value="model"
        @input="model = ($event.currentTarget as HTMLInputElement).value"
        :class="{ 'with-trailing': type === 'password' }"
        :type="type === 'password' && reveal ? 'text' : type"
        :aria-describedby="description"
        :aria-invalid="Boolean(error) || undefined"
      />
      <button
        v-if="type === 'password'"
        type="button"
        class="app-icon-button field-trailing"
        :aria-label="reveal ? '隐藏密码' : '显示密码'"
        :aria-pressed="reveal"
        @click="reveal = !reveal"
      >
        <component :is="reveal ? EyeOff : Eye" :size="19" aria-hidden="true" />
      </button>
    </div>
    <p v-if="description" :id="description" class="app-field-hint">{{ error || hint }}</p>
  </div>
</template>
