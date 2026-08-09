<template>
  <div class="chat-panel">
    <!-- WS status banner -->
    <div v-if="wsStatus === 'connecting'" class="ws-status reconnecting">正在连接…</div>
    <div v-else-if="wsStatus === 'failed'" class="ws-status failed">连接失败，请刷新页面</div>

    <!-- Messages -->
    <div class="messages-list" ref="scrollEl">
      <MessageBubble
        v-for="msg in convStore.messages"
        :key="msg.id"
        :message="msg"
      />

      <!-- Streaming -->
      <div v-if="convStore.isStreaming || convStore.isThinking" class="message message-assistant streaming">
        <StreamingStatus :hide-step-info="convStore.tasks.length > 0" />
        <TaskPlanCard
          v-if="convStore.tasks.length > 0"
          :tasks="convStore.tasks"
          :tool-calls="convStore.activeToolCalls"
        />
        <div v-if="untaskedToolCalls.length" class="streaming-tool-calls">
          <ToolCallCard
            v-for="tc in untaskedToolCalls"
            :key="tc.callId"
            :call="tc"
            :default-expanded="true"
          />
        </div>
        <div v-if="convStore.streamingContent" class="message-content">
          <div v-html="renderedStreaming" />
        </div>
      </div>

      <!-- Pending selection prompts -->
      <SelectionDialog
        v-for="prompt in convStore.pendingPrompts"
        :key="prompt.promptId"
        v-bind="prompt"
        @resolve="handleResolve"
        @cancel="handleCancel"
      />
    </div>

    <!-- Composer -->
    <Composer
      :is-streaming="convStore.isStreaming || convStore.isThinking"
      :agent-slug="agentSlug"
      :ws-status="wsStatus"
      @submit="handleSubmit"
      @abort="handleAbort"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import { useConversationStore } from '@/stores/conversation'
import { useAgentStore } from '@/stores/agent'
import { useWebSocket } from '@/composables/useWebSocket'
import { renderMarkdown } from '@/utils/markdown'
import MessageBubble from './MessageBubble.vue'
import StreamingStatus from './StreamingStatus.vue'
import ToolCallCard from './ToolCallCard.vue'
import TaskPlanCard from './TaskPlanCard.vue'
import SelectionDialog from './SelectionDialog.vue'
import Composer from './composer/Composer.vue'

const props = defineProps<{
  conversationId: string
  agentSlug?: string
}>()

const convStore = useConversationStore()
const agentStore = useAgentStore()
const scrollEl = ref<HTMLElement | null>(null)

const untaskedToolCalls = computed(() =>
  convStore.activeToolCalls.filter((tc) => !tc.taskId),
)

const convIdRef = computed(() => props.conversationId)
const { send, abort: wsAbort, status: wsStatus } = useWebSocket(convIdRef)

watch(wsStatus, (status) => {
  if (status === 'connected' && convStore.pendingOnboardingMessage) {
    const msg = convStore.pendingOnboardingMessage
    convStore.pendingOnboardingMessage = null
    nextTick(() => handleSubmit({ content: msg }))
  }
})

const renderedStreaming = computed(() => renderMarkdown(convStore.streamingContent))

watch(
  () => [convStore.messages.length, convStore.streamingContent],
  () => nextTick(() => {
    if (scrollEl.value) scrollEl.value.scrollTop = scrollEl.value.scrollHeight
  }),
)

function handleSubmit(payload: { content: string; config_id?: string }) {
  if (!props.conversationId) return

  convStore.addMessage({
    id: `user-${Date.now()}`,
    role: 'user',
    content: payload.content,
    timestamp: Date.now(),
  })
  convStore.startThinking()

  const sent = send({
    type: 'message',
    content: payload.content,
    agent_id: agentStore.currentAgent?.slug,
    config_id: payload.config_id ?? agentStore.selectedConfigId,
  })
  if (!sent) {
    convStore.stopThinking()
    convStore.addMessage({
      id: `err-${Date.now()}`,
      role: 'assistant',
      content: 'WebSocket 未连接，无法发送消息。请刷新页面重试。',
      isError: true,
      timestamp: Date.now(),
    })
  }
}

function handleAbort() {
  wsAbort()
  convStore.abortStreaming()
}

function handleResolve(
  promptId: string,
  value: string,
  meta?: { secret?: boolean; serviceKey?: string; environment?: string; saveToProjectSecrets?: boolean; saveToUserTokens?: boolean },
) {
  send({
    type: 'user_selection_response',
    prompt_id: promptId,
    value,
    ...(meta?.secret && { secret: true }),
    ...(meta?.serviceKey && { service_key: meta.serviceKey }),
    ...(meta?.environment && { environment: meta.environment }),
    ...(meta?.saveToProjectSecrets && { save_to_project_secrets: true }),
    ...(meta?.saveToUserTokens && { save_to_user_tokens: true }),
  })
  convStore.resolvePrompt(promptId)
}

function handleCancel(promptId: string) {
  send({ type: 'user_selection_response', prompt_id: promptId, value: '__cancelled__' })
  convStore.resolvePrompt(promptId)
}
</script>
