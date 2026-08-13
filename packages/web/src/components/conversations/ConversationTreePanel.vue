<template>
  <div class="conv-tree">
    <div class="conv-tree-header">
      <span class="conv-tree-header-title">对话历史</span>
      <button class="conv-tree-new-btn" title="新建对话" @click="emit('new-conversation')">+</button>
    </div>

    <div v-if="error" class="conv-tree-error">{{ error }}</div>
    <div v-if="!conversations.length" class="conv-tree-empty">暂无对话</div>
    <div v-else class="conv-tree-list">
      <ConversationTreeItem
        v-for="conv in conversations"
        :key="conv.conversation_id"
        :conversation="conv"
        :is-active="convStore.conversationId === conv.conversation_id"
        :is-expanded="expandedIds.has(conv.conversation_id)"
        :is-streaming="!!convStore.streamingIds[conv.conversation_id] || !!conv.is_running"
        :tasks="tasksFor(conv)"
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
import { closeConnection } from '@/composables/useWebSocket'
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
const error = ref<string | null>(null)

// Seq guard: a stale response for a previous project/agent must not
// overwrite the current list (the 5s poll + watch both fire overlapping loads).
let loadSeq = 0

async function load() {
  if (!props.projectId || !props.agentSlug) return
  const seq = ++loadSeq
  try {
    const list = await conversationsApi.list(props.projectId, props.agentSlug)
    if (seq !== loadSeq) return
    conversations.value = list
    error.value = null
  } catch (e) {
    if (seq !== loadSeq) return
    error.value = e instanceof Error ? e.message : '加载会话列表失败'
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
    error.value = e instanceof Error ? e.message : '加载会话失败'
    console.error('Failed to load conversation', e)
  }
}

async function toggleExpand(id: string) {
  if (expandedIds.has(id)) {
    expandedIds.delete(id)
    return
  }
  expandedIds.add(id)
  await ensureTasks(id)
}

/** 懒加载会话任务到 taskCache；force 时无视已有缓存重新拉取。 */
async function ensureTasks(id: string, opts: { force?: boolean } = {}) {
  if (taskCache.has(id) && !opts.force) return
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

/** 活动会话流式期间用 store 实时任务（WS 已更新状态），其余用 DB 快照缓存。 */
function tasksFor(conv: ConversationItem): AgentTask[] {
  if (conv.conversation_id === convStore.conversationId && convStore.tasks.length > 0) {
    return convStore.tasks
  }
  return taskCache.get(conv.conversation_id) ?? []
}

async function deleteConversation(id: string) {
  if (!confirm('确认删除此对话？')) return
  try {
    await conversationsApi.delete(id)
    conversations.value = conversations.value.filter((c) => c.conversation_id !== id)
    expandedIds.delete(id)
    taskCache.delete(id)
    // Tear down the client-side session for the deleted conversation: close
    // its WS connection (background connections stay open on switch — a
    // deleted conversation must not keep one alive) and drop its runtime
    // (messages, streaming state, localStorage draft).
    closeConnection(id)
    convStore.removeRuntime(id)
    if (convStore.conversationId === id) convStore.reset()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '删除会话失败'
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

// 当前会话默认展开并预取任务缓存；活动会话切换时展开新的那个。
watch(
  () => convStore.conversationId,
  (id) => {
    if (!id) return
    expandedIds.add(id)
    ensureTasks(id)
  },
  { immediate: true },
)

// 活动会话一轮流式结束后 store 运行时任务被清空（回落到 DB 快照）——
// 此时强制重拉，让展开区显示 turn 结束后的最终进度。id 守卫防止
// 切换会话时旧 id 的"结束"误触发。
watch(
  [
    () => convStore.conversationId,
    () => (convStore.conversationId ? !!convStore.streamingIds[convStore.conversationId] : false),
  ],
  ([id, streaming], [prevId, prevStreaming]) => {
    if (id && prevId === id && prevStreaming && !streaming) {
      ensureTasks(id, { force: true })
    }
  },
)

onMounted(() => {
  pollTimer = setInterval(load, 5_000)
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<style scoped>
.conv-tree-error {
  font-size: 0.78rem;
  color: var(--color-danger, #e53e3e);
  padding: 0.5rem 0.75rem;
  text-align: center;
}
</style>
