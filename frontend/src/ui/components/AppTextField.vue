<script setup lang="ts">
import { MTextField } from '@m3ui-vue/m3ui-vue'
import { Eye, EyeOff } from '@lucide/vue'
import { computed, ref, useAttrs, useId } from 'vue'
import { useUiEngine } from '../engines'

defineOptions({ inheritAttrs: false })

const props = withDefaults(defineProps<{
  label: string
  type?: 'text' | 'password' | 'number' | 'datetime-local' | 'date'
  hint?: string
  error?: string
  multiline?: boolean
  rows?: number
  name?: string
  required?: boolean
  disabled?: boolean
  readonly?: boolean
  autocomplete?: string
  placeholder?: string
}>(), { type: 'text', rows: 4 })
const model = defineModel<string>({ required: true })
const emit = defineEmits<{ input: [event: Event]; change: [event: Event] }>()
const attrs = useAttrs()
const engine = useUiEngine()
const id = useId()
const reveal = ref(false)
const description = computed(() => props.error || props.hint ? `${id}-description` : undefined)
const password = computed(() => !props.multiline && props.type === 'password')
const inputType = computed(() => password.value && reveal.value ? 'text' : props.type)
// Keep the browser's date/time picker and numeric stepping, including min, max and step.
const material = computed(() => engine.applied === 'md3e' && (props.multiline || props.type === 'text' || password.value))
const miuix = computed(() => engine.applied === 'miuix' && (props.multiline || props.type === 'text') ? engine.miuix?.MiuixInput : undefined)
const nativeProps = computed(() => ({
  name: props.name,
  required: props.required,
  readonly: props.readonly,
  disabled: props.disabled,
  autocomplete: props.autocomplete,
  placeholder: props.placeholder,
}))

// Forward the constraints and accessibility attributes that the library leaves off its inner field.
function applyInputAttributes(root: HTMLElement) {
  if (!miuix.value) return
  const input = root.querySelector('input, textarea')
  if (!input) return
  const extra = {
    id, name: props.name, autocomplete: props.autocomplete, required: props.required,
    maxlength: attrs.maxlength, minlength: attrs.minlength, pattern: attrs.pattern, inputmode: attrs.inputmode,
    rows: props.multiline ? props.rows : undefined,
    'aria-invalid': props.error ? 'true' : undefined,
    'aria-describedby': description.value,
  }
  for (const [attribute, value] of Object.entries(extra)) {
    if (value == null || value === false) input.removeAttribute(attribute)
    else input.setAttribute(attribute, value === true ? '' : String(value))
  }
}
const vFieldInput = { mounted: applyInputAttributes, updated: applyInputAttributes }

function update(event: Event) {
  model.value = (event.target as HTMLInputElement | HTMLTextAreaElement).value
}
</script>

<template>
  <div v-if="material" class="app-field library-field material-field" :data-invalid="Boolean(error)"
    @input="emit('input', $event)" @change="emit('change', $event)">
    <MTextField v-model="model" v-bind="$attrs" variant="outlined" field-bg="var(--md-field-surface)" :type="inputType" :name="name"
      :label="label" :aria-label="label" :label-position="multiline || label.length > 12 ? 'above' : 'cutout'"
      :placeholder="placeholder" :multiline="multiline" :rows="rows" :autocomplete="autocomplete"
      :required="required" :disabled="disabled" :readonly="readonly" :error="error" :hint="hint">
      <template v-if="password" #trailing>
        <button type="button" class="app-icon-button" :aria-label="reveal ? '隐藏密码' : '显示密码'" :disabled="disabled"
          :aria-pressed="reveal" @click="reveal = !reveal">
          <component :is="reveal ? EyeOff : Eye" :size="19" aria-hidden="true" />
        </button>
      </template>
    </MTextField>
  </div>
  <div v-else v-field-input class="app-field" :class="{ 'library-field': miuix }"
    :data-invalid="Boolean(error)" @input="emit('input', $event)" @change="emit('change', $event)">
    <label :for="id" class="app-field-label">{{ label }}</label>
    <div class="app-input-wrap" :class="{ 'with-password-button': password }">
      <component :is="miuix" v-if="miuix" v-model="model" :single-line="!multiline"
        :placeholder="placeholder" :disabled="disabled" :readonly="readonly" />
      <component :is="multiline ? 'textarea' : 'input'" v-else :id="id" v-bind="{ ...$attrs, ...nativeProps }"
        :type="multiline ? undefined : inputType" :rows="multiline ? rows : undefined" :value="model"
        :aria-describedby="description" :aria-invalid="Boolean(error) || undefined" @input="update" />
      <button v-if="password" type="button" class="app-icon-button field-trailing"
        :aria-label="reveal ? '隐藏密码' : '显示密码'" :aria-pressed="reveal" @click="reveal = !reveal">
        <component :is="reveal ? EyeOff : Eye" :size="19" aria-hidden="true" />
      </button>
    </div>
    <p v-if="description" :id="description" class="app-field-hint">{{ error || hint }}</p>
  </div>
</template>

<style scoped>
.material-field :deep(textarea) { resize: vertical; }
.material-field .app-icon-button { pointer-events: auto; }
.with-password-button :deep(input) { padding-inline-end: 3.35rem; }
</style>
