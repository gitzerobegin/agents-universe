<template>
  <div class="chat-page">
    <ChatPanel
      v-if="conversationId"
      :conversation-id="conversationId"
      :agent-slug="agentSlug ?? undefined"
    />
    <div v-else class="chat-empty">
      <div v-if="loading" class="thinking-indicator">
        <span class="thinking-dot" /><span class="thinking-dot" /><span class="thinking-dot" />
      </div>
      <template v-else>
        <p v-if="loadError" class="chat-empty-error">{{ loadError }}</p>
        <p class="chat-empty-hint">开始一段新对话</p>
        <!-- without !agentSlug the button stayed clickable with no
        agent selected and created an agent-less conversation that the
        backend could never run. (loading already hides the button entirely.) -->
        <button class="btn-primary" :disabled="!agentSlug" @click="startChat">开始聊天</button>
      </template>
    </div>
  </div>
</template>

<style scoped>
.chat-empty-error {
  color: var(--color-error, #f38ba8);
  font-size: 13px;
  margin-bottom: 12px;
}
</style>

<script lang="ts">
// Module-level monotonic seq shared with AppLayout's "+ 新建对话" button:
// an in-flight getLatest response must not resurrect the OLD latest
// conversation over a freshly reset empty state .
let latestSeq = 0
export function invalidateLatestConversation() {
  latestSeq++
}
</script>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useConversationStore } from '@/stores/conversation'
import { useAgentStore } from '@/stores/agent'
import { useProjectStore } from '@/stores/project'
import { conversationsApi } from '@/api/conversations'
import { ApiError } from '@/api/client'
import { buildOnboardingKickoff } from '@/utils/onboarding'
import { closeAllConnections } from '@/composables/useWebSocket'
import ChatPanel from '@/components/chat/ChatPanel.vue'

const route = useRoute()
const router = useRouter()
const convStore = useConversationStore()
const agentStore = useAgentStore()
const projectStore = useProjectStore()

const loading = ref(false)
// A dead project URL (typed by hand, deleted project, stale tab) makes both
// getLatest and create 404; without this the page shows a clickable button
// that does nothing, silently.
const loadError = ref<string | null>(null)
const pendingOnboarding = ref(false)
// The project the pending onboarding kickoff belongs to. The ?onboarding=1
// query watcher and the projectId/agentSlug watchers fire in the SAME flush
// for a new-project navigation (and the agent auto-resolves right after), so
// clearing the flag unconditionally would swallow the kickoff the query
// watcher just set. Only a switch to a
// DIFFERENT project invalidates it.
let onboardingPid: string | null = null
const projectId = computed(() => route.params.projectId as string)
const agentSlug = computed(() => agentStore.currentAgent?.slug ?? null)
const conversationId = computed(() => convStore.conversationId)

function invalidateOnboardingIfProjectChanged() {
  if (onboardingPid !== null && onboardingPid !== projectId.value) {
    pendingOnboarding.value = false
    onboardingPid = null
  }
}

async function loadLatestConversation() {
  if (convStore.conversationId) return
  if (!projectId.value || !agentSlug.value) return

  const seq = ++latestSeq
  const pid = projectId.value
  const slug = agentSlug.value
  loading.value = true
  loadError.value = null
  try {
    const latest = await conversationsApi.getLatest(pid, slug)
    if (seq !== latestSeq) return
    if (latest?.conversation_id) {
      convStore.startConversation(latest.conversation_id)
      const [msgs, tasks] = await Promise.all([
        conversationsApi.getMessages(latest.conversation_id),
        conversationsApi.getTasks(latest.conversation_id),
      ])
      if (seq !== latestSeq) return
      convStore.loadHistory(msgs, latest.conversation_id)
      if (convStore.conversationId === latest.conversation_id) convStore.setTasks(tasks, latest.conversation_id)
    }
  } catch (e) {
    // A stale response (superseded by a project/agent switch) must not paint
    // its failure onto the now-active empty state.
    if (seq !== latestSeq) return
    loadError.value = e instanceof ApiError && e.status === 404
      ? '项目不存在或已被删除，请从左侧重新选择项目。'
      : '加载会话失败，请重试。'
    console.error('Failed to load latest conversation', e)
  } finally {
    if (seq === latestSeq) loading.value = false
  }
}

onMounted(() => {
  if (route.query.onboarding === '1') {
    pendingOnboarding.value = true
    onboardingPid = projectId.value
    router.replace({ query: {} })
  }
  if (route.query.new === '1') {
    // "+ 新建对话" from a non-chat page: show the fresh empty state instead
    // of auto-restoring the old latest conversation .
    router.replace({ query: {} })
    return
  }
  loadLatestConversation()
})

// Application-internal onboarding (?onboarding=1 from ProjectPickerDialog /
// CreateProjectDialog) can arrive while this page is already mounted — the
// onMounted check above misses it, so watch the query too.
watch(
  () => route.query.onboarding,
  (val) => {
    if (val === '1') {
      pendingOnboarding.value = true
      onboardingPid = projectId.value
      router.replace({ query: {} })
    }
  },
)

// "+ 新建对话" while the chat page is already mounted pushes ?new=1 onto the
// SAME route (AppLayout.handleNewConversation), so the component does not
// remount and the onMounted check above misses it. Left uncleaned, the marker
// would make the next F5 reload skip restoring the latest conversation.
watch(
  () => route.query.new,
  (val) => {
    if (val === '1') {
      router.replace({ query: {} })
    }
  },
)

watch(agentSlug, (slug) => {
  if (slug) {
    // A switch to a different project invalidates an in-flight onboarding
    // kickoff: consuming it later would start the OLD project's onboarding
    // message in the NEW project (the category is read at consume time).
    // Same-project agent re-resolution (auto parse after project creation)
    // must NOT clear it .
    invalidateOnboardingIfProjectChanged()
    closeAllConnections()
    convStore.reset()
    loadLatestConversation()
  }
})

// Global agents (敏捷三智能体 etc.) span projects — switching project with
// the same agent leaves agentSlug unchanged, so the agentSlug watch never
// fires: the new project's latest conversation would never load and the old
// project's WebSocket stays open. Reset + reload symmetric with the watch
// above. (projectStore.reset also resets convStore, so reset() here is a
// cheap idempotent backstop for non-reset switch paths.)
watch(projectId, () => {
  // See the agentSlug watch: only a different-project switch invalidates
  // the onboarding kickoff .
  invalidateOnboardingIfProjectChanged()
  closeAllConnections()
  convStore.reset()
  loadLatestConversation()
})

async function startChat() {
  // Same monotonic guard as loadLatestConversation: the create() round-trip
  // can land after a project/agent switch reset everything. Without the seq
  // check, project A's new conversation overwrites the (now active) B
  // conversation and every message goes to the wrong project.
  const seq = ++latestSeq
  const pid = projectId.value
  loading.value = true
  loadError.value = null
  try {
    const data = await conversationsApi.create(pid, agentSlug.value)
    if (seq !== latestSeq) return
    convStore.startConversation(data.conversation_id)
    if (pendingOnboarding.value) {
      pendingOnboarding.value = false
      onboardingPid = null
      convStore.pendingOnboardingMessage = buildOnboardingKickoff(projectStore.currentProject?.category)
    }
  } catch (e) {
    // Same stale-response guard as loadLatestConversation: the failure must
    // only surface on the empty state it belongs to.
    if (seq !== latestSeq) return
    loadError.value = e instanceof ApiError && e.status === 404
      ? '项目不存在或已被删除，请从左侧重新选择项目。'
      : '创建会话失败，请重试。'
    console.error('Failed to start conversation', e)
  } finally {
    if (seq === latestSeq) loading.value = false
  }
}
</script>
