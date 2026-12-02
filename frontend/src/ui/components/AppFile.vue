<script setup lang="ts">
import { FileUp } from '@lucide/vue'
import { useId } from 'vue'

defineProps<{ label: string; accept: string; hint?: string; required?: boolean; disabled?: boolean }>()
const model = defineModel<File | null>({ required: true })
const id = useId()

function select(event: Event) {
  model.value = (event.currentTarget as HTMLInputElement).files?.[0] ?? null
}
</script>

<template>
  <div class="app-field">
    <label :for="id" class="app-field-label"><FileUp :size="16" aria-hidden="true" /> {{ label }}</label>
    <input
      :id="id"
      type="file"
      :accept="accept"
      :required="required"
      :disabled="disabled"
      :aria-describedby="hint ? `${id}-hint` : undefined"
      @change="select"
    />
    <p v-if="hint" :id="`${id}-hint`" class="app-field-hint">{{ hint }}</p>
  </div>
</template>
