import { ref, watch, onUnmounted } from 'vue'
import type { Ref } from 'vue'
import { useConversationStore } from '@/stores/conversation'
import { useKnowledgeStore } from '@/stores/knowledge'
import { useMemoryStore } from '@/stores/memory'
import { conversationsApi } from '@/api/conversations'
import { apiBase } from '@/utils/basePath'
import type { WsStatus, WsMessage, ToolCallRecord, ImageRecord, SelectionPrompt, PersonalMemory, EpisodicMemory } from '@/types'

const MAX_RETRIES = 3
const BACKOFF_MS = [1000, 2000, 4000]
const PING_INTERVAL_MS = 30_000

export function useWebSocket(conversationId: Ref<string | null>) {
  const status = ref<WsStatus>('disconnected')
  const conv = useConversationStore()
  const knowledge = useKnowledgeStore()
  const memory = useMemoryStore()
  let ws: WebSocket | null = null
  let retries = 0
  let retryTimer: ReturnType<typeof setTimeout> | null = null
  let pingTimer: ReturnType<typeof setInterval> | null = null
  let connectedConversationId: string | null = null
  let terminalMessageId: string | null = null

  function connect(id: string) {
    cleanup()
    status.value = 'connecting'
    retries = 0
    open(id)
  }

  function open(id: string) {
    let errorFired = false
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    ws = new WebSocket(`${proto}://${location.host}${apiBase}/ws/conversations/${id}`)

    ws.onopen = () => {
      const reconnecting = connectedConversationId === id
      connectedConversationId = id
      status.value = 'connected'
      retries = 0
      startPing()
      if (reconnecting) {
        conv.clearStreamingState()
        void reloadHistory(id)
      }
    }

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data as string) as WsMessage
        dispatch(msg)
      } catch {
        // ignore malformed frames
      }
    }

    ws.onclose = () => {
      if (errorFired) return
      if (status.value === 'connected') {
        status.value = 'disconnected'
      }
      scheduleRetry(id)
    }

    ws.onerror = () => {
      errorFired = true
      status.value = 'disconnected'
      scheduleRetry(id)
    }
  }

  async function reloadHistory(id: string) {
    try {
      const [messages, tasks] = await Promise.all([
        conversationsApi.getMessages(id),
        conversationsApi.getTasks(id),
      ])
      conv.loadHistory(messages, id)
      if (conversationId.value === id) conv.setTasks(tasks)
    } catch {
      // A later reconnect or manual refresh can recover the persisted history.
    }
  }

  function scheduleRetry(id: string) {
    if (retries >= MAX_RETRIES) {
      status.value = 'failed'
      return
    }
    retryTimer = setTimeout(() => {
      retries++
      open(id)
    }, BACKOFF_MS[retries] ?? 4000)
  }

  function dispatch(msg: WsMessage) {
    switch (msg.type) {
      case 'stream_delta':
        conv.appendDelta(msg.delta as string)
        break
      case 'stream_end': {
        const messageId = msg.message_id as string | undefined
        if (messageId && messageId === terminalMessageId) {
          terminalMessageId = null
          break
        }
        if (conv.streamingContent || conv.activeToolCalls.length > 0 || conv.streamingImages.length > 0) {
          conv.finalizeStreaming(messageId ?? `assistant-${Date.now()}`)
        } else {
          conv.stopStreaming()
        }
        break
      }
      case 'token_update':
        conv.setTokens(msg.used as number, msg.budget as number)
        break
      case 'knowledge_loaded':
        conv.setLoadedKnowledge((msg.files ?? msg.slugs) as string[])
        knowledge.setLoadedThisTurn((msg.files ?? msg.slugs) as string[])
        break
      case 'knowledge_updated':
        knowledge.triggerRefresh()
        break
      case 'task_plan_created':
        conv.setTasks(msg.tasks)
        break
      case 'task_started':
        conv.updateTask(msg.task_id as string, {
          status: 'running',
          currentStep: msg.current_step as string | undefined,
          nextStep: msg.next_step as string | undefined,
          progressCompleted: msg.progress_completed as number | undefined,
          progressTotal: msg.progress_total as number | undefined,
        })
        break
      case 'task_progress':
        conv.updateTask(msg.task_id as string, {
          currentStep: msg.current_step as string | undefined,
          nextStep: msg.next_step as string | undefined,
          progressCompleted: msg.progress_completed as number | undefined,
          progressTotal: msg.progress_total as number | undefined,
        })
        break
      case 'task_completed':
        conv.updateTask(msg.task_id as string, { status: 'completed', summary: msg.summary as string | undefined })
        break
      case 'task_failed':
        conv.updateTask(msg.task_id as string, { status: 'failed', error: msg.error as string | undefined })
        break
      case 'tool_call_preparing':
        conv.addToolCall({
          callId: msg.call_id as string,
          tool: msg.tool as string,
          input: {},
          status: 'preparing',
          taskId: msg.task_id as string | undefined,
        } satisfies ToolCallRecord)
        break
      case 'tool_call_start':
        conv.upgradeToolCall(
          msg.call_id as string,
          (msg.input ?? {}) as Record<string, unknown>,
          {
            taskId: msg.task_id as string | undefined,
            currentStep: msg.current_step as string | undefined,
            nextStep: msg.next_step as string | undefined,
          },
        )
        break
      case 'tool_call_end': {
        const output = (msg.output ?? {}) as Record<string, unknown>
        const tcStatus = (msg.status as ToolCallRecord['status'])
          ?? (output.error ? 'error' : 'done')
        conv.completeToolCall(msg.call_id as string, output, tcStatus)
        break
      }
      case 'context_usage':
        conv.setContextUsage({
          staticFiles: (msg.static_files ?? 0) as number,
          dynamicFiles: (msg.dynamic_files ?? 0) as number,
          deferredFiles: (msg.deferred_files ?? 0) as number,
          overflowFiles: (msg.overflow_files ?? 0) as number,
          conversationHistoryTokens: (msg.conversation_history_tokens ?? 0) as number,
          pendingTaskTokens: (msg.pending_task_tokens ?? 0) as number,
          totalBudget: (msg.total_budget ?? 0) as number,
        })
        break
      case 'knowledge_dynamic_load':
        knowledge.addDynamicLoad({ slug: msg.slug as string, boundToTask: (msg.task_id as string) ?? null })
        break
      case 'knowledge_dynamic_unload': {
        const unloadSlugs = (msg.slugs as string[] | undefined) ?? (msg.slug ? [msg.slug as string] : [])
        for (const s of unloadSlugs) knowledge.removeDynamicLoad(s)
        break
      }
      case 'model_selected':
        conv.setModelInfo((msg.provider ?? msg.tier) as string, msg.model as string)
        break
      case 'image_output': {
        const images = msg.images as ImageRecord[]
        conv.addStreamingImages(images)
        // Cache images to IndexedDB for offline access
        import('@/utils/imageCache').then(({ cacheImages }) => {
          cacheImages(images.map((i) => i.url))
        })
        break
      }
      case 'user_selection_required':
        conv.addPendingPrompt({
          promptId: msg.prompt_id as string,
          fieldKey: msg.field_key as string ?? '',
          question: msg.question as string,
          options: (msg.options ?? []) as SelectionPrompt['options'],
          allowOther: msg.allow_other as boolean ?? true,
          kind: (msg.kind as SelectionPrompt['kind']) ?? 'selection',
          title: msg.title as string | undefined,
          message: msg.message as string | undefined,
          secret: msg.secret as boolean | undefined,
          taskId: msg.task_id as string | undefined,
          serviceKey: msg.service_key as string | undefined,
          environment: msg.environment as string | undefined,
          saveToProjectSecrets: msg.save_to_project_secrets as boolean | undefined,
          saveToUserTokens: msg.save_to_user_tokens as boolean | undefined,
        })
        // Mark the running user_confirm tool call as done so UI stops showing "工具运行中"
        for (const tc of conv.activeToolCalls) {
          if (tc.tool === 'user_confirm' && tc.status === 'running') {
            conv.completeToolCall(tc.callId, {}, 'done')
            break
          }
        }
        break
      case 'memory_saved':
        if (msg.memory) {
          memory.addPersonalMemory(msg.memory as PersonalMemory)
        } else {
          memory.triggerRefresh()
        }
        break
      case 'memory_archived':
        memory.archivePersonalMemory(msg.memory_id as string)
        break
      case 'session_memory_added':
        memory.addSessionNote(msg.note as string)
        break
      case 'episode_generated':
        memory.addEpisode(msg.episode as EpisodicMemory)
        break
      case 'secrets_updated':
        Promise.all([
          import('@/stores/projectSecrets'),
          import('@/stores/project'),
        ]).then(([{ useProjectSecretsStore }, { useProjectStore }]) => {
          const pid = useProjectStore().currentProject?.project_id
          if (pid) useProjectSecretsStore().load(pid)
        })
        break
      case 'user_tokens_updated':
        import('@/stores/userTokens').then(({ useUserTokensStore }) => {
          useUserTokensStore().load()
        })
        break
      case 'budget_exceeded':
        // The conversation budget is observational only. Keep the active turn
        // running and surface the updated usage without forcing a new session.
        conv.setTokens(msg.used as number, msg.budget as number)
        break
      case 'error': {
        const messageId = (msg.stream_message_id as string) ?? `err-${Date.now()}`
        terminalMessageId = messageId
        conv.clearStreamingState()
        conv.addMessage({
          id: messageId,
          role: 'assistant',
          content: (msg.message as string) ?? 'An error occurred.',
          isError: true,
          timestamp: Date.now(),
        })
        break
      }
    }
  }

  function send(payload: WsMessage): boolean {
    if (!ws || ws.readyState !== WebSocket.OPEN) return false
    ws.send(JSON.stringify(payload))
    return true
  }

  function abort() {
    send({ type: 'abort' })
  }

  function startPing() {
    stopPing()
    pingTimer = setInterval(() => {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'ping' }))
      }
    }, PING_INTERVAL_MS)
  }

  function stopPing() {
    if (pingTimer) {
      clearInterval(pingTimer)
      pingTimer = null
    }
  }

  function cleanup() {
    stopPing()
    if (retryTimer) {
      clearTimeout(retryTimer)
      retryTimer = null
    }
    if (ws) {
      ws.onclose = null
      ws.close()
      ws = null
    }
  }

  watch(
    conversationId,
    (id) => {
      if (id) {
        connect(id)
      } else {
        cleanup()
        status.value = 'disconnected'
      }
    },
    { immediate: true },
  )

  onUnmounted(cleanup)

  return { send, abort, status }
}
