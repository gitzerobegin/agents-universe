<template>
  <div class="conv-tree">
    <div class="conv-tree-header">
      <span class="conv-tree-header-title">对话历史</span>
      <button class="conv-tree-new-btn" title="新建对话" @click="emit('new-conversation')">+</button>
    </div>

    <div v-if="!conversations.length" class="conv-tree-empty">暂无对话</div>
    <div v-else class="conv-tree-list">
      <ConversationTreeItem
        v-for="conv in conversations"
        :key="conv.conversation_id"
        :conversation="conv"
        :is-active="convStore.conversationId === conv.conversation_id"
        :is-expanded="expandedIds.has(conv.conversation_id)"
        :is-streaming="!!convStore.streamingIds[conv.conversation_id] || !!conv.is_running"
        :tasks="taskCache.get(conv.conversation_id) ?? []"
        @select="selectConversation(conv)"
        @toggle-expand="toggleExpand(conv.conversation_id)"
        @delete="deleteConversation(conv.conversation_id)"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted, watch } from 'vue'
import { useConversationStore } from '@/stores/conversation'
import { conversationsApi } from '@/api/conversations'
import { mapDbTasks } from '@/stores/conversation'
import type { ConversationItem, AgentTask } from '@/types'
import ConversationTreeItem from './ConversationTreeItem.vue'

const props = defineProps<{ projectId?: string; agentSlug?: string }>()
const emit = defineEmits<{ 'new-conversation': [] }>()

const convStore = useConversationStore()
const conversations = ref<ConversationItem[]>([])
const expandedIds = reactive(new Set<string>())
const taskCache = reactive(new Map<string, AgentTask[]>())

let pollTimer: ReturnType<typeof setInterval> | null = null

async function load() {
  if (!props.projectId || !props.agentSlug) return
  try {
    const list = await conversationsApi.list(props.projectId, props.agentSlug)
    conversations.value = list
  } catch (e) {
    console.error('Failed to load conversations', e)
  }
}

async function selectConversation(conv: ConversationItem) {
  if (convStore.conversationId === conv.conversation_id) return
  convStore.startConversation(conv.conversation_id)
  try {
    const [msgs, tasks] = await Promise.all([
      conversationsApi.getMessages(conv.conversation_id),
      conversationsApi.getTasks(conv.conversation_id),
    ])
    convStore.loadHistory(msgs, conv.conversation_id)
    if (convStore.conversationId === conv.conversation_id) {
      convStore.setTasks(tasks, conv.conversation_id)
      taskCache.set(conv.conversation_id, mapDbTasks(tasks))
    }
  } catch (e) {
    console.error('Failed to load conversation', e)
  }
}

async function toggleExpand(id: string) {
  if (expandedIds.has(id)) {
    expandedIds.delete(id)
    return
  }
  expandedIds.add(id)
  if (!taskCache.has(id)) {
    try {
      const tasks = await conversationsApi.getTasks(id)
      taskCache.set(id, mapDbTasks(tasks))
      // Limit cache size
      if (taskCache.size > 50) {
        const firstKey = taskCache.keys().next().value
        if (firstKey) taskCache.delete(firstKey)
      }
    } catch { /* ignore */ }
  }
}

async function deleteConversation(id: string) {
  if (!confirm('确认删除此对话？')) return
  try {
    await conversationsApi.delete(id)
    conversations.value = conversations.value.filter((c) => c.conversation_id !== id)
    if (convStore.conversationId === id) convStore.reset()
  } catch (e) {
    console.error('Failed to delete conversation', e)
  }
}

watch([() => props.projectId, () => props.agentSlug], load, { immediate: true })

/** Reload the conversation list when a conversation starts streaming,
 *  so that newly-created conversations appear in the sidebar immediately
 *  instead of waiting for the next 5-second poll. */
const streamingKeyCount = computed(() => Object.keys(convStore.streamingIds).length)
watch(streamingKeyCount, (n, old) => {
  if (n > old) load()
})

onMounted(() => {
  pollTimer = setInterval(load, 5_000)
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
})
</script>
