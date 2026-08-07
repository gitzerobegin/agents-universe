<template>
  <div class="task-tree-item" :class="task.status">
    <div class="task-header">
      <span class="task-status-icon">{{ statusIcon }}</span>
      <span class="task-title">{{ task.title }}</span>
      <span v-if="task.modelTier" class="task-tier-badge">{{ task.modelTier }}</span>
      <span v-if="progressText" class="task-progress">{{ progressText }}</span>
    </div>
    <div v-if="task.status === 'running' && task.currentStep" class="task-step-info">
      <span class="current-step">{{ task.currentStep }}</span>
      <span v-if="task.nextStep" class="next-step">→ {{ task.nextStep }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { AgentTask } from '@/types'

const props = defineProps<{ task: AgentTask }>()

const statusIcon = computed(() => {
  switch (props.task.status) {
    case 'pending': return '○'
    case 'running': return '⟳'
    case 'completed': return '✓'
    case 'failed': return '✗'
    case 'skipped': return '⊘'
    default: return '○'
  }
})

const progressText = computed(() => {
  if (props.task.progressTotal && props.task.progressTotal > 0) {
    return `${props.task.progressCompleted ?? 0}/${props.task.progressTotal}`
  }
  return null
})
</script>

<style scoped>
.task-header {
  display: flex;
  align-items: center;
  gap: 0.3rem;
}
.task-progress {
  font-size: 0.72rem;
  color: var(--color-text-muted);
  margin-left: auto;
}
.task-step-info {
  margin-left: 1.4rem;
  font-size: 0.72rem;
  color: var(--color-text-secondary);
  margin-top: 0.15rem;
}
.current-step {
  color: var(--color-accent);
}
.next-step {
  color: var(--color-text-muted);
  margin-left: 0.3rem;
}
</style>
