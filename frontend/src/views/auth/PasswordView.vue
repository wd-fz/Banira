<script setup lang="ts">
import AuthFrame from './AuthFrame.vue'
import PasswordForm from './PasswordForm.vue'
</script>

<template>
  <AuthFrame>
    <section class="stack">
      <div class="page-heading">
        <div><h1>修改初始密码</h1><p>设置新密码后即可进入工作台。</p></div>
      </div>
      <PasswordForm initial />
    </section>
  </AuthFrame>
</template>
