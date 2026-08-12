<template>
  <div class="chat-panel">
    <!-- WS status banner -->
    <div v-if="wsStatus === 'connecting'" class="ws-status reconnecting">正在连接…</div>
    <div v-else-if="wsStatus === 'failed'" class="ws-status failed">连接失败，请刷新页面</div>

    <!-- Compress toolbar -->
    <div v-if="convStore.messages.length > 0" class="compress-toolbar">
      <button
        class="compress-btn"
        :disabled="isCompressDisabled"
        @click="handleCompress"
      >
        <Shrink :size="14" />
        <span>{{ compressing ? '压缩中…' : '压缩上下文' }}</span>
      </button>
    </div>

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
        <div v-if="convStore.streamingContent && runningTaskCount <= 1" class="message-content">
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
      :project-id="projectId"
      :conversation-id="props.conversationId"
      @submit="handleSubmit"
      @abort="handleAbort"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import { Shrink } from 'lucide-vue-next'
import { conversationsApi } from '@/api/conversations'
import { useConversationStore } from '@/stores/conversation'
import { useAgentStore } from '@/stores/agent'
import { useProjectStore } from '@/stores/project'
import { useWebSocket } from '@/composables/useWebSocket'
import { renderMarkdown } from '@/utils/markdown'
import type { AttachmentRecord, ImageRecord } from '@/types'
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
const projectStore = useProjectStore()
const scrollEl = ref<HTMLElement | null>(null)

const projectId = computed(() => projectStore.currentProject?.project_id ?? '')

const untaskedToolCalls = computed(() =>
  convStore.activeToolCalls.filter((tc) => !tc.taskId),
)

const runningTaskCount = computed(() =>
  convStore.tasks.filter(t => t.status === 'running').length,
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

function handleSubmit(payload: { content: string; config_id?: string; attachments?: AttachmentRecord[] }) {
  if (!props.conversationId) return

  const attachments = payload.attachments ?? []
  const imageRecords: ImageRecord[] = attachments
    .filter(a => a.media_type.startsWith('image/'))
    .map(a => ({ id: a.id, url: a.url, alt: a.name }))
  const fileAttachments = attachments.filter(a => !a.media_type.startsWith('image/'))

  convStore.addMessage({
    id: `user-${Date.now()}`,
    role: 'user',
    content: payload.content,
    images: imageRecords.length ? imageRecords : undefined,
    attachments: fileAttachments.length ? fileAttachments : undefined,
    timestamp: Date.now(),
  })
  convStore.startThinking()

  const sent = send({
    type: 'message',
    content: payload.content,
    agent_id: agentStore.currentAgent?.slug,
    config_id: payload.config_id ?? agentStore.selectedConfigId,
    ...(attachments.length ? { attachments } : {}),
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

const compressing = ref(false)
const isCompressDisabled = computed(
  () => convStore.isStreaming || convStore.isThinking || compressing.value,
)

async function handleCompress() {
  if (!props.conversationId || compressing.value) return
  if (!window.confirm('将把早期对话压缩为摘要并替换，确定吗？')) return
  compressing.value = true
  try {
    const res = await conversationsApi.compress(props.conversationId)
    convStore.loadHistory(res.messages, props.conversationId)
  } catch (e) {
    window.alert(e instanceof Error ? e.message : '压缩失败，请重试。')
  } finally {
    compressing.value = false
  }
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
