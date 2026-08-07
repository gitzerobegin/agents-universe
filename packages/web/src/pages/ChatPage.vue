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
import { conversationsApi } from '@/api/conversations'
import ChatPanel from '@/components/chat/ChatPanel.vue'

const route = useRoute()
const router = useRouter()
const convStore = useConversationStore()
const agentStore = useAgentStore()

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
      if (convStore.conversationId === latest.conversation_id) convStore.setTasks(tasks)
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
      convStore.pendingOnboardingMessage = ONBOARDING_KICKOFF
    }
  } catch (e) {
    console.error('Failed to start conversation', e)
  } finally {
    loading.value = false
  }
}

const ONBOARDING_KICKOFF = [
  'This is a newly created project. Run project onboarding:',
  '1. Check existing project-scoped personal memories — only ask for items not already saved.',
  '2. Ask for non-secret customer/project config (issue tracker key, source control host, API base URLs, etc.) and save each as project_setting memory.',
  '3. For secrets/tokens, use secure prompts (user_confirm with secret=true) that save to project secrets — never ask for plaintext.',
  '4. For third-party API integrations, help the user populate integrations/custom-api knowledge with endpoint catalogs.',
  '5. Do NOT write customer info into framework templates or knowledge files — only shared durable project facts go into project knowledge.',
].join('\n')
</script>
