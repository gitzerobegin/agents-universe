<template>
  <div class="task-plan-card">
    <div class="task-plan-header" @click="collapsed = !collapsed">
      <span class="task-plan-icon">{{ collapsed ? '▶' : '▼' }}</span>
      <span class="task-plan-title">执行计划</span>
      <span class="task-plan-progress">{{ completedCount }}/{{ tasks.length }}</span>
    </div>
    <div v-if="!collapsed" class="task-plan-body">
      <div
        v-for="task in tasks"
        :key="task.id"
        class="task-plan-item"
        :class="'task-plan-' + task.status"
      >
        <div class="task-plan-item-header">
          <span class="task-plan-status-icon" :class="'task-status-' + task.status">{{ statusIcon(task.status) }}</span>
          <span class="task-plan-item-title">{{ task.title }}</span>
          <span v-if="task.modelTier" class="task-plan-tier">{{ task.modelTier }}</span>
        </div>
        <div v-if="task.status === 'failed' && task.error" class="task-plan-error">{{ task.error }}</div>
        <div v-if="task.status === 'completed' && task.summary" class="task-plan-summary">{{ task.summary }}</div>
        <!-- Tool calls belonging to this task -->
        <div v-if="taskToolCalls(task.id).length" class="task-plan-tools">
          <ToolCallCard
            v-for="tc in taskToolCalls(task.id)"
            :key="tc.callId"
            :call="tc"
            :default-expanded="tc.status === 'running' || tc.status === 'preparing'"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import type { AgentTask, ToolCallRecord } from '@/types'
import ToolCallCard from './ToolCallCard.vue'

const props = defineProps<{
  tasks: AgentTask[]
  toolCalls: ToolCallRecord[]
}>()

const collapsed = ref(false)

const completedCount = computed(() =>
  props.tasks.filter((t) => t.status === 'completed').length,
)

function taskToolCalls(taskId: string): ToolCallRecord[] {
  return props.toolCalls.filter((tc) => tc.taskId === taskId)
}

function statusIcon(status: AgentTask['status']): string {
  switch (status) {
    case 'pending': return '○'
    case 'running': return '⟳'
    case 'completed': return '✓'
    case 'failed': return '✗'
    case 'skipped': return '⏭'
    default: return '○'
  }
}
</script>
