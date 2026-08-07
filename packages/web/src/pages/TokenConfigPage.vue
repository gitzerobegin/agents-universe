<template>
  <div class="token-config-page">
    <TokenConfigModal @close="$router.back()" />
  </div>
</template>

<script setup lang="ts">
import TokenConfigModal from '@/components/settings/TokenConfigModal.vue'
</script>
