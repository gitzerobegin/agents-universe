<template>
  <div class="conv-tree-item-wrapper">
    <div class="conv-tree-item" :class="{ active: isActive }" @click="emit('select')">
      <button class="conv-tree-chevron" :class="{ expanded: isExpanded }" @click.stop="emit('toggle-expand')">
        <ChevronDown v-if="isExpanded" :size="12" />
        <ChevronRight v-else :size="12" />
      </button>
      <div class="conv-tree-info">
        <span class="conv-tree-title">{{ conversation.title || '未命名对话' }}</span>
        <div class="conv-tree-meta">
          <span>{{ conversation.message_count }} 条消息</span>
          <span>{{ relativeTime(conversation.updated_at ?? conversation.created_at) }}</span>
        </div>
      </div>
      <span v-if="hasRunningTasks" class="conv-tree-spinner" />
      <button class="conv-tree-delete-btn" title="删除" @click.stop="emit('delete')">🗑</button>
    </div>

    <div v-if="isExpanded && tasks.length" class="conv-tree-tasks">
      <TaskTreeItem v-for="task in tasks" :key="task.id" :task="task" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { ChevronDown, ChevronRight } from 'lucide-vue-next'
import { relativeTime } from '@/utils/time'
import type { ConversationItem, AgentTask } from '@/types'
import TaskTreeItem from './TaskTreeItem.vue'

const props = defineProps<{
  conversation: ConversationItem
  isActive: boolean
  isExpanded: boolean
  tasks: AgentTask[]
}>()

const emit = defineEmits<{
  select: []
  'toggle-expand': []
  delete: []
}>()

const hasRunningTasks = computed(() => props.tasks.some((t) => t.status === 'running'))
</script>
