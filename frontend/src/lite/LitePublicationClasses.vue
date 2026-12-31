<script setup lang="ts">
import { computed } from 'vue'
import { classSelection } from '../app/publications'
import type { Option } from '../app/models'

const props = defineProps<{ classes: Option[]; disabled: boolean }>()
const selected = defineModel<string[]>({ required: true })
const state = computed(() => classSelection(props.classes, selected.value))
</script>

<template>
  <fieldset class="check-group" :disabled="disabled">
    <legend>目标班级</legend>
    <p v-if="!classes.length" class="muted">暂无可发布的班级。</p>
    <template v-else>
      <label>
        <input type="checkbox" :checked="state.all" :indeterminate="state.partial" @change="selected = state.toggleAll()">
        全选班级 <span aria-hidden="true">（{{ state.count }}/{{ classes.length }}）</span>
      </label>
      <label v-for="item in classes" :key="item.id">
        <input v-model="selected" name="class" type="checkbox" :value="item.id">
        {{ item.text }}
      </label>
    </template>
  </fieldset>
</template>
