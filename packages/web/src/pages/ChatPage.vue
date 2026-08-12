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
        <p class="chat-empty-hint">开始一段新对话</p>
        <button class="btn-primary" @click="startChat">开始聊天</button>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useConversationStore } from '@/stores/conversation'
import { useAgentStore } from '@/stores/agent'
import { useProjectStore } from '@/stores/project'
import { conversationsApi } from '@/api/conversations'
import { buildOnboardingKickoff } from '@/utils/onboarding'
import { closeAllConnections } from '@/composables/useWebSocket'
import ChatPanel from '@/components/chat/ChatPanel.vue'

const route = useRoute()
const router = useRouter()
const convStore = useConversationStore()
const agentStore = useAgentStore()
const projectStore = useProjectStore()

const loading = ref(false)
const pendingOnboarding = ref(false)
const projectId = computed(() => route.params.projectId as string)
const agentSlug = computed(() => agentStore.currentAgent?.slug ?? null)
const conversationId = computed(() => convStore.conversationId)

async function loadLatestConversation() {
  if (convStore.conversationId) return
  if (!projectId.value || !agentSlug.value) return

  loading.value = true
  try {
    const latest = await conversationsApi.getLatest(projectId.value, agentSlug.value)
    if (latest?.conversation_id) {
      convStore.startConversation(latest.conversation_id)
      const [msgs, tasks] = await Promise.all([
        conversationsApi.getMessages(latest.conversation_id),
        conversationsApi.getTasks(latest.conversation_id),
      ])
      convStore.loadHistory(msgs, latest.conversation_id)
      if (convStore.conversationId === latest.conversation_id) convStore.setTasks(tasks, latest.conversation_id)
    }
  } catch (e) {
    console.error('Failed to load latest conversation', e)
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  if (route.query.onboarding === '1') {
    pendingOnboarding.value = true
    router.replace({ query: {} })
  }
  loadLatestConversation()
})

watch(agentSlug, (slug) => {
  if (slug) {
    closeAllConnections()
    convStore.reset()
    loadLatestConversation()
  }
})

async function startChat() {
  loading.value = true
  try {
    const data = await conversationsApi.create(projectId.value, agentSlug.value)
    convStore.startConversation(data.conversation_id)
    if (pendingOnboarding.value) {
      pendingOnboarding.value = false
      convStore.pendingOnboardingMessage = buildOnboardingKickoff(projectStore.currentProject?.category)
    }
  } catch (e) {
    console.error('Failed to start conversation', e)
  } finally {
    loading.value = false
  }
}
</script>
