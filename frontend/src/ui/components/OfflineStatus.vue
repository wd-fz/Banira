<script setup lang="ts">
import { useRoute } from 'vue-router'
import { applyAppUpdate, online, startOfflineShell, updateReady } from '../../app/offline'

const route = useRoute()
startOfflineShell()
</script>
<template>
  <p v-if="!online" role="status">当前离线。已打开的题目可继续作答，联网后才能交卷。</p>
  <p v-if="updateReady" role="status">
    有新版本可用。
    <button v-if="route.name === 'settings' || route.name === 'login'" type="button" @click="applyAppUpdate">更新并刷新</button>
    <span v-else>完成当前操作后，可在个人设置中更新。</span>
  </p>
</template>
