<script setup lang="ts">
import { useUiController } from '../../app/controller'
import type { StudentAssignments } from '../../app/models'
import { useQuery } from '../../app/useQuery'
import { useUiEngine } from '../../ui/engines'
import MaterialAssignments from '../../ui/engines/md3e/Assignments.vue'
import MiuixAssignments from '../../ui/engines/miuix/Assignments.vue'
import { useAssignmentBoard } from './assignments'

const props = defineProps<{ model: StudentAssignments }>()
const engine = useUiEngine()
const { viewer } = useUiController()
const { draft, field, update, page } = useQuery()
const status = field('status')
const query = field('q')
const search = draft('q')
const board = useAssignmentBoard(() => props.model)
</script>

<template>
  <component :is="engine.applied === 'miuix' ? MiuixAssignments : MaterialAssignments"
    v-model:query="search" :board="board" :status="status" :searching="!!query"
    :title="`你好，${viewer?.displayName ?? '同学'}`"
    @filter="value => update({ status: value || undefined })" @search="q => update({ q: q.trim() || undefined })" @page="page" />
</template>
