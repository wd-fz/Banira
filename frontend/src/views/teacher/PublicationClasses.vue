<script setup lang="ts">
import { computed } from 'vue'
import type { Option } from '../../app/models'

const props = defineProps<{ classes: Option[]; disabled: boolean }>()
const selected = defineModel<string[]>({ required: true })
const count = computed(() => {
  const ids = new Set(selected.value)
  return props.classes.filter(item => ids.has(item.id)).length
})
const all = computed(() => props.classes.length > 0 && count.value === props.classes.length)

function toggleAll() {
  selected.value = all.value ? [] : props.classes.map(item => item.id)
}
</script>

<template>
  <fieldset class="check-group" :disabled="disabled">
    <legend>目标班级</legend>
    <p v-if="!classes.length" class="muted">暂无可发布的班级。</p>
    <template v-else>
      <label>
        <input type="checkbox" :checked="all" :indeterminate="count > 0 && !all" @change="toggleAll">
        全选班级 <span aria-hidden="true">（{{ count }}/{{ classes.length }}）</span>
      </label>
      <label v-for="item in classes" :key="item.id">
        <input v-model="selected" name="class" type="checkbox" :value="item.id">
        {{ item.text }}
      </label>
    </template>
  </fieldset>
</template>
