<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { ListPage } from '../app/models'

const props = defineProps<{ rows: ListPage<unknown> }>()
const route = useRoute()
const last = computed(() => Math.max(1, Math.ceil(props.rows.total / props.rows.pageSize)))
</script>

<template>
  <nav v-if="last > 1" aria-label="分页">
    <RouterLink v-if="rows.page > 1" :to="{ query: { ...route.query, page: rows.page - 1 } }">上一页</RouterLink>
    第 {{ rows.page }} 页，共 {{ last }} 页
    <RouterLink v-if="rows.page < last" :to="{ query: { ...route.query, page: rows.page + 1 } }">下一页</RouterLink>
  </nav>
</template>
