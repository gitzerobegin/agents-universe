import { ref, watch, computed } from 'vue'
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
const MAX_CONNECTIONS = 5

interface ConnectionEntry {
  ws: WebSocket | null
  status: Ref<WsStatus>
  retries: number
  retryTimer: ReturnType<typeof setTimeout> | null
  pingTimer: ReturnType<typeof setInterval> | null
  connectedConversationId: string | null
  terminalMessageId: string | null
}

// Module-level state: one entry per conversation with an open WS
const _connections = new Map<string, ConnectionEntry>()

/** Close the oldest idle (non-streaming) connection to stay under the limit. */
function _closeOldestIdle(excludeId: string) {
  const conv = useConversationStore()
  for (const [id] of _connections) {
    if (id === excludeId) continue
    const isStreaming = !!conv.streamingIds[id]
    if (!isStreaming) {
      _cleanupConnection(id)
      return
    }
  }
  // If all are streaming, close the oldest anyway
  const firstId = _connections.keys().next().value
  if (firstId && firstId !== excludeId) {
    _cleanupConnection(firstId)
  }
}

function _cleanupConnection(id: string) {
  const entry = _connections.get(id)
  if (!entry) return
  if (entry.pingTimer) {
    clearInterval(entry.pingTimer)
    entry.pingTimer = null
  }
  if (entry.retryTimer) {
    clearTimeout(entry.retryTimer)
    entry.retryTimer = null
  }
  if (entry.ws) {
    entry.ws.onclose = null
    entry.ws.onerror = null
    entry.ws.onmessage = null
    entry.ws.close()
    entry.ws = null
  }
  _connections.delete(id)
}

/** Close all WS connections (used on project/agent switch). */
export function closeAllConnections() {
  for (const id of Array.from(_connections.keys())) {
    _cleanupConnection(id)
  }
}

export function useWebSocket(conversationId: Ref<string | null>) {
  const conv = useConversationStore()
  const knowledge = useKnowledgeStore()
  const memory = useMemoryStore()

  const status = computed<WsStatus>(() => {
    if (!conversationId.value) return 'disconnected'
    return _connections.get(conversationId.value)?.status.value ?? 'disconnected'
  })

  function connect(id: string) {
    // If already connected and open, just ensure status is correct
    const existing = _connections.get(id)
    if (existing?.ws && existing.ws.readyState === WebSocket.OPEN) {
      existing.status.value = 'connected'
      return
    }

    // Enforce max connections
    if (_connections.size >= MAX_CONNECTIONS) {
      _closeOldestIdle(id)
    }

    // Clean up any broken connection for this ID
    if (existing) {
      _cleanupConnection(id)
    }

    const statusRef = ref<WsStatus>('connecting')
    const entry: ConnectionEntry = {
      ws: null,
      status: statusRef,
      retries: 0,
      retryTimer: null,
      pingTimer: null,
      connectedConversationId: null,
      terminalMessageId: null,
    }
    _connections.set(id, entry)
    _open(id, entry)
  }

  function _open(id: string, entry: ConnectionEntry) {
    let errorFired = false
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${location.host}${apiBase}/ws/conversations/${id}`)
    entry.ws = ws

    ws.onopen = () => {
      const reconnecting = entry.connectedConversationId === id
      entry.connectedConversationId = id
      entry.status.value = 'connected'
      entry.retries = 0
      _startPing(id, entry)
      if (reconnecting) {
        conv.clearStreamingState(id)
        void _reloadHistory(id)
      }
    }

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data as string) as WsMessage
        _dispatch(id, msg, entry)
      } catch {
        // ignore malformed frames
      }
    }

    ws.onclose = () => {
      if (errorFired) return
      if (entry.status.value === 'connected') {
        entry.status.value = 'disconnected'
      }
      _scheduleRetry(id, entry)
    }

    ws.onerror = () => {
      errorFired = true
      entry.status.value = 'disconnected'
      _scheduleRetry(id, entry)
    }
  }

  async function _reloadHistory(id: string) {
    try {
      const [messages, tasks] = await Promise.all([
        conversationsApi.getMessages(id),
        conversationsApi.getTasks(id),
      ])
      conv.loadHistory(messages, id)
      conv.setTasks(tasks, id)
    } catch {
      // A later reconnect or manual refresh can recover the persisted history.
    }
  }

  function _scheduleRetry(id: string, entry: ConnectionEntry) {
    if (entry.retries >= MAX_RETRIES) {
      entry.status.value = 'failed'
      return
    }
    entry.retryTimer = setTimeout(() => {
      entry.retries++
      _open(id, entry)
    }, BACKOFF_MS[entry.retries] ?? 4000)
  }

  function _dispatch(convId: string, msg: WsMessage, entry: ConnectionEntry) {
    switch (msg.type) {
      case 'sync':
        conv.applySync(convId, {
          streamingContent: (msg.streaming_text as string) || '',
          toolCalls: (msg.tool_calls as ToolCallRecord[]) || [],
        })
        break
      case 'stream_delta':
        conv.appendDelta(msg.delta as string, msg.task_id as string | undefined, convId)
        break
      case 'stream_end': {
        const messageId = msg.message_id as string | undefined
        const taskId = msg.task_id as string | undefined
        if (messageId && messageId === entry.terminalMessageId) {
          entry.terminalMessageId = null
          break
        }
        if (taskId) {
          // Task stream end: route to per-task finalize
          conv.finalizeStreaming(messageId ?? `task-${Date.now()}`, taskId, convId)
        } else if (conv.hasStreamingContent(convId)) {
          conv.finalizeStreaming(messageId ?? `assistant-${Date.now()}`, undefined, convId)
        } else {
          conv.stopStreaming(convId)
        }
        break
      }
      case 'token_update':
        conv.setTokens(msg.used as number, msg.budget as number, convId)
        break
      case 'knowledge_loaded':
        conv.setLoadedKnowledge((msg.files ?? msg.slugs) as string[], convId)
        knowledge.setLoadedThisTurn((msg.files ?? msg.slugs) as string[])
        break
      case 'knowledge_updated':
        knowledge.triggerRefresh()
        break
      case 'task_plan_created':
        conv.setTasks(msg.tasks, convId)
        break
      case 'task_started':
        conv.updateTask(msg.task_id as string, {
          status: 'running',
          currentStep: msg.current_step as string | undefined,
          nextStep: msg.next_step as string | undefined,
          progressCompleted: msg.progress_completed as number | undefined,
          progressTotal: msg.progress_total as number | undefined,
        }, convId)
        break
      case 'task_progress':
        conv.updateTask(msg.task_id as string, {
          currentStep: msg.current_step as string | undefined,
          nextStep: msg.next_step as string | undefined,
          progressCompleted: msg.progress_completed as number | undefined,
          progressTotal: msg.progress_total as number | undefined,
        }, convId)
        break
      case 'task_completed':
        conv.updateTask(msg.task_id as string, { status: 'completed', summary: msg.summary as string | undefined }, convId)
        break
      case 'task_failed':
        conv.updateTask(msg.task_id as string, { status: 'failed', error: msg.error as string | undefined }, convId)
        break
      case 'tool_call_preparing':
        conv.addToolCall({
          callId: msg.call_id as string,
          tool: msg.tool as string,
          input: {},
          status: 'preparing',
          taskId: msg.task_id as string | undefined,
        } satisfies ToolCallRecord, convId)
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
          convId,
        )
        break
      case 'tool_call_end': {
        const output = (msg.output ?? {}) as Record<string, unknown>
        const tcStatus = (msg.status as ToolCallRecord['status'])
          ?? (output.error ? 'error' : 'done')
        conv.completeToolCall(msg.call_id as string, output, tcStatus, convId)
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
        }, convId)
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
        conv.setModelInfo((msg.provider ?? msg.tier) as string, msg.model as string, convId)
        break
      case 'image_output': {
        const images = msg.images as ImageRecord[]
        conv.addStreamingImages(images, convId)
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
        }, convId)
        // Mark the running user_confirm tool call as done so UI stops showing "工具运行中"
        for (const tc of conv.getActiveToolCalls(convId)) {
          if (tc.tool === 'user_confirm' && tc.status === 'running') {
            conv.completeToolCall(tc.callId, {}, 'done', convId)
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
        conv.setTokens(msg.used as number, msg.budget as number, convId)
        break
      case 'error': {
        const messageId = (msg.stream_message_id as string) ?? `err-${Date.now()}`
        entry.terminalMessageId = messageId
        conv.clearStreamingState(convId)
        conv.addMessage({
          id: messageId,
          role: 'assistant',
          content: (msg.message as string) ?? 'An error occurred.',
          isError: true,
          timestamp: Date.now(),
        }, convId)
        break
      }
    }
  }

  function send(payload: WsMessage): boolean {
    const id = conversationId.value
    if (!id) return false
    const entry = _connections.get(id)
    if (!entry?.ws || entry.ws.readyState !== WebSocket.OPEN) return false
    entry.ws.send(JSON.stringify(payload))
    return true
  }

  function abort() {
    send({ type: 'abort' })
  }

  function _startPing(_id: string, entry: ConnectionEntry) {
    if (entry.pingTimer) clearInterval(entry.pingTimer)
    entry.pingTimer = setInterval(() => {
      if (entry.ws && entry.ws.readyState === WebSocket.OPEN) {
        entry.ws.send(JSON.stringify({ type: 'ping' }))
      }
    }, PING_INTERVAL_MS)
  }

  watch(
    conversationId,
    (id) => {
      if (id) {
        connect(id)
      }
      // Don't disconnect old connections - they continue in background
    },
    { immediate: true },
  )

  return { send, abort, status }
}
