import { defineStore } from 'pinia'
import { ref, computed, reactive } from 'vue'
import type {
  Message,
  ToolCallRecord,
  ImageRecord,
  AttachmentRecord,
  SelectionPrompt,
  AgentTask,
  ContextUsage,
  DbMessage,
  DbTask,
} from '@/types'

/**
 * Map tasks to the UI shape. Accepts both the DB row shape (`task_id`,
 * snake_case fields) and the live websocket event shape (`id`, camelCase)
 * emitted by `task_plan_created` - the live path previously lost every id,
 * so `updateTask` never matched and statuses never updated.
 */
export function mapDbTasks(tasks: DbTask[]): AgentTask[] {
  return tasks.map((t) => {
    const raw = t as DbTask & { id?: string }
    return {
      id: raw.task_id ?? raw.id ?? '',
      title: raw.title ?? '',
      status: (raw.status as AgentTask['status']) ?? 'pending',
      modelTier: raw.estimated_complexity ?? undefined,
      summary: raw.result_summary ?? undefined,
      error: raw.error_message ?? undefined,
      currentStep: raw.current_step ?? undefined,
      nextStep: raw.next_step ?? undefined,
      progressCompleted: raw.progress_completed ?? undefined,
      progressTotal: raw.progress_total ?? undefined,
      dependsOn: raw.depends_on ?? undefined,
    }
  })
}

/** An optimistic user message awaiting its server-side confirmation. */
interface PendingInjection {
  optimisticId: string
  content: string
  /** Backfilled by input_queued (null in the claim-window buffer path). */
  serverId: string | null
}

/** Per-conversation streaming / runtime state. */
interface ConversationRuntime {
  messages: Message[]
  streamingContent: string
  streamingByTask: Record<string, string>
  isThinking: boolean
  isStreaming: boolean
  streamingStartTime: number | null
  tokensUsed: number
  tokenBudget: number
  contextUsage: ContextUsage | null
  tasks: AgentTask[]
  loadedKnowledge: string[]
  activeToolCalls: ToolCallRecord[]
  streamingImages: ImageRecord[]
  streamingFiles: AttachmentRecord[]
  currentModelTier: string | null
  currentModelName: string | null
  pendingPrompts: SelectionPrompt[]
  pendingInjected: PendingInjection[]
}

function createRuntime(): ConversationRuntime {
  return {
    messages: [],
    streamingContent: '',
    streamingByTask: {},
    isThinking: false,
    isStreaming: false,
    streamingStartTime: null,
    tokensUsed: 0,
    tokenBudget: 128000,
    contextUsage: null,
    tasks: [],
    loadedKnowledge: [],
    activeToolCalls: [],
    streamingImages: [],
    streamingFiles: [],
    currentModelTier: null,
    currentModelName: null,
    pendingPrompts: [],
    pendingInjected: [],
  }
}

export const useConversationStore = defineStore('conversation', () => {
  const activeId = ref<string | null>(null)
  const runtimes = new Map<string, ConversationRuntime>()
  const pendingOnboardingMessage = ref<string | null>(null)

  /** Track which conversations are streaming (for sidebar indicator).
   *  Uses a reactive object (not Set) so that property access in templates
   *  is reliably tracked by Vue's reactivity system through Pinia. */
  const streamingIds = reactive<Record<string, boolean>>({})

  function ensureRuntime(id: string): ConversationRuntime {
    let rt = runtimes.get(id)
    if (!rt) {
      rt = reactive(createRuntime()) as ConversationRuntime
      runtimes.set(id, rt)
    }
    return rt
  }

  function getRuntime(id?: string): ConversationRuntime | undefined {
    const targetId = id ?? activeId.value
    if (!targetId) return undefined
    return runtimes.get(targetId)
  }

  /** Mark a conversation as streaming (or clear the flag). */
  function _updateStreamingFlag(id: string, isStreaming: boolean) {
    const rt = runtimes.get(id)
    const hasActivity = rt && (rt.isStreaming || rt.isThinking || rt.activeToolCalls.some(tc => tc.status === 'running' || tc.status === 'preparing'))
    if (isStreaming || hasActivity) {
      streamingIds[id] = true
    } else {
      delete streamingIds[id]
    }
  }

  // ── Computed: expose active runtime properties reactively ──────────

  const conversationId = computed(() => activeId.value)

  const activeRuntime = computed(() => {
    if (!activeId.value) return undefined
    return ensureRuntime(activeId.value)
  })

  const messages = computed(() => activeRuntime.value?.messages ?? [])
  const streamingContent = computed(() => activeRuntime.value?.streamingContent ?? '')
  const isThinking = computed(() => activeRuntime.value?.isThinking ?? false)
  const isStreaming = computed(() => activeRuntime.value?.isStreaming ?? false)
  const streamingStartTime = computed(() => activeRuntime.value?.streamingStartTime ?? null)
  const tokensUsed = computed(() => activeRuntime.value?.tokensUsed ?? 0)
  const tokenBudget = computed(() => activeRuntime.value?.tokenBudget ?? 128000)
  const contextUsage = computed(() => activeRuntime.value?.contextUsage ?? null)
  const tasks = computed(() => activeRuntime.value?.tasks ?? [])
  const loadedKnowledge = computed(() => activeRuntime.value?.loadedKnowledge ?? [])
  const activeToolCalls = computed(() => activeRuntime.value?.activeToolCalls ?? [])
  const streamingImages = computed(() => activeRuntime.value?.streamingImages ?? [])
  const currentModelTier = computed(() => activeRuntime.value?.currentModelTier ?? null)
  const currentModelName = computed(() => activeRuntime.value?.currentModelName ?? null)
  const pendingPrompts = computed(() => activeRuntime.value?.pendingPrompts ?? [])

  // ── Mutation methods (accept optional targetId) ───────────────────

  function startThinking(targetId?: string) {
    const id = targetId ?? activeId.value!
    const rt = ensureRuntime(id)
    rt.isThinking = true
    _updateStreamingFlag(id, true)
  }

  function stopThinking(targetId?: string) {
    const rt = getRuntime(targetId)
    if (rt) {
      rt.isThinking = false
      _updateStreamingFlag(targetId ?? activeId.value!, false)
    }
  }

  function stopStreaming(targetId?: string) {
    const id = targetId ?? activeId.value
    if (!id) return
    const rt = ensureRuntime(id)
    rt.isStreaming = false
    rt.isThinking = false
    rt.streamingStartTime = null
    // a finished turn must not leak its in-flight state into the
    // next one — otherwise the TaskPlanCard re-renders last turn's tasks and
    // the next message snapshots stale tool calls/images. Message bubbles
    // already carry their own copies (pushStreamingMessage snapshots).
    rt.activeToolCalls = []
    rt.streamingImages = []
    rt.streamingFiles = []
    rt.tasks = []
    _updateStreamingFlag(id, false)
  }

  function setConversationId(id: string) {
    activeId.value = id
    _saveConversationId(id)
  }

  function startConversation(id: string) {
    activeId.value = id
    _saveConversationId(id)
    // Ensure runtime exists but don't reset existing state
    ensureRuntime(id)
  }

  function _saveConversationId(id: string) {
    try {
      const projectId = localStorage.getItem('agents-universe:currentProjectId')
      if (projectId) {
        localStorage.setItem(`agents-universe:conv:${projectId}`, id)
      }
    } catch { /* ignore */ }
  }

  function _saveDraft(targetId?: string) {
    const id = targetId ?? activeId.value
    if (!id) return
    const rt = runtimes.get(id)
    if (!rt) return
    if (!rt.activeToolCalls.length && !rt.streamingContent && !rt.streamingImages.length && !rt.streamingFiles.length) return
    try {
      localStorage.setItem(`agents-universe:draft:${id}`, JSON.stringify({
        activeToolCalls: rt.activeToolCalls,
        streamingContent: rt.streamingContent,
        streamingImages: rt.streamingImages,
        streamingFiles: rt.streamingFiles,
        tasks: rt.tasks,
        savedAt: Date.now(),
      }))
    } catch { /* quota exceeded */ }
  }

  function _clearDraft(targetId?: string) {
    const id = targetId ?? activeId.value
    if (!id) return
    try { localStorage.removeItem(`agents-universe:draft:${id}`) } catch { /* ignore */ }
  }

  function _applyDraft(targetId: string) {
    if (!targetId) return
    const rt = ensureRuntime(targetId)
    try {
      const raw = localStorage.getItem(`agents-universe:draft:${targetId}`)
      if (!raw) return
      const draft = JSON.parse(raw) as {
        activeToolCalls: ToolCallRecord[]
        streamingContent: string
        streamingImages: ImageRecord[]
        streamingFiles: AttachmentRecord[]
        tasks: AgentTask[]
        savedAt: number
      }
      // Expire drafts older than 2 hours
      if (Date.now() - draft.savedAt > 2 * 60 * 60 * 1000) {
        localStorage.removeItem(`agents-universe:draft:${targetId}`)
        return
      }
      if (!draft.activeToolCalls?.length && !draft.streamingContent) return
      const recovered: Message = {
        // Unique per interruption: with a fixed `recovered-{targetId}` id, a
        // SECOND interruption in the same runtime (draft re-saved, loadHistory
        // re-run) hits the dedup guard below and silently drops the recovery
        // message — plus deletes the fresh draft. Keying on savedAt gives each
        // interruption its own message and lets the guard keep working as the
        // once-per-draft dedup it is.
        id: `recovered-${targetId}-${draft.savedAt}`,
        role: 'assistant',
        content: draft.streamingContent || '',
        toolCalls: draft.activeToolCalls?.map((tc) => ({
          ...tc,
          status: (tc.status === 'running' || tc.status === 'preparing') ? 'error' as const : tc.status,
          output: (tc.status === 'running' || tc.status === 'preparing')
            ? { error: '页面刷新时执行中断，以下为中断前记录' }
            : tc.output,
        })),
        images: draft.streamingImages?.length ? draft.streamingImages : undefined,
        attachments: draft.streamingFiles?.length ? draft.streamingFiles : undefined,
        isError: true,
        timestamp: draft.savedAt,
      }
      // Dedup: _applyDraft runs again on reconnect/history refresh — without
      // this guard the same recovery message is appended once per load.
      if (rt.messages.some((m) => m.id === recovered.id)) {
        localStorage.removeItem(`agents-universe:draft:${targetId}`)
        return
      }
      rt.messages = [...rt.messages, recovered]
      if (draft.tasks?.length) rt.tasks = draft.tasks
    } catch { /* ignore */ }
  }

  function getSavedConversationId(projectId: string): string | null {
    try {
      return localStorage.getItem(`agents-universe:conv:${projectId}`)
    } catch { return null }
  }

  function clearProjectStorage(projectId: string) {
    try {
      const savedId = getSavedConversationId(projectId)
      const knownIds = new Set([activeId.value, savedId].filter((id): id is string => Boolean(id)))
      for (const id of knownIds) localStorage.removeItem(`agents-universe:draft:${id}`)
      localStorage.removeItem(`agents-universe:conv:${projectId}`)
    } catch { /* ignore storage failures */ }
  }

  function loadHistory(msgs: DbMessage[], targetConversationId?: string) {
    const id = targetConversationId ?? activeId.value
    if (!id) return
    const rt = ensureRuntime(id)

    const history = msgs
      .filter((m) => m.role === 'user' || m.role === 'assistant')
      .map((m) => ({
        id: m.message_id,
        role: m.role as 'user' | 'assistant',
        content: m.content,
        toolCalls: (m.tool_calls ?? []).map((tc) => {
          const storedStatus = tc.status as ToolCallRecord['status']
          const status = (storedStatus === 'running' || storedStatus === 'preparing')
            ? 'error'
            : storedStatus ?? (tc.output?.error ? 'error' : 'done')
          const output = tc.output ?? (status === 'error' ? { error: '工具调用未正常结束' } : undefined)
          return {
            callId: tc.call_id,
            tool: tc.tool,
            input: tc.input,
            output,
            status,
            ...(tc.task_id ? { taskId: tc.task_id } : {}),
          }
        }),
        images: m.images?.length ? m.images.map((img) => ({
          ...img,
          id: img.id || img.url,
        })) : undefined,
        attachments: m.attachments?.length ? m.attachments : undefined,
        interrupted: m.interrupted || undefined,
        timestamp: new Date(m.created_at).getTime(),
      }))

    // Do not let a delayed history request erase the optimistic user message or
    // the in-flight assistant response for this same conversation.
    if (rt.isThinking || rt.isStreaming) {
      const persisted = new Set(history.map((message) => message.id))
      // the server may have persisted the optimistic user
      // message under a server-generated id, so an id-only filter would keep
      // the local copy next to the persisted one — same role + same content
      // counts as the same message within this short in-flight window.
      rt.messages = [...history, ...rt.messages.filter((message) => {
        if (persisted.has(message.id)) return false
        if (message.role === 'user'
            && history.some((h) => h.role === 'user' && h.content === message.content)) {
          return false
        }
        return true
      })]
      return
    }
    // `rt.messages = history` would drop locally-recovered
    // draft messages (they live only in localStorage, never in the DB) — a
    // reconnect right after an interruption would then re-append them via
    // _applyDraft with a fresh id. Preserve already-recovered messages
    // across the history reload so the _applyDraft dedup guard can match
    // them by id.
    // Preserve already-recovered messages across the history reload so the
    // _applyDraft dedup guard can match them by id. They are recovery notes
    // for an interrupted execution — semantically the LAST message, so they
    // belong at the tail, not the top (prepending moved them above the whole
    // history on a second reconnect).
    const localRecovered = rt.messages.filter((m) => m.id.startsWith('recovered-'))
    rt.messages = history
    rt.messages = [...rt.messages, ...localRecovered]
    // Append any in-progress execution that was interrupted before DB persist
    if (id) _applyDraft(id)
  }

  function addMessage(msg: Message, targetId?: string) {
    const rt = ensureRuntime(targetId ?? activeId.value!)
    rt.messages.push(msg)
  }

  function removeMessage(messageId: string, targetId?: string) {
    const id = targetId ?? activeId.value
    if (!id) return
    const rt = getRuntime(id)
    if (!rt) return
    rt.messages = rt.messages.filter((m) => m.id !== messageId)
  }

  function appendDelta(delta: string, taskId?: string, targetId?: string) {
    // A malformed frame missing `delta` must not render the literal string
    // "undefined" into the message text .
    if (!delta) return
    const id = targetId ?? activeId.value!
    const rt = ensureRuntime(id)
    if (taskId) {
      rt.streamingByTask[taskId] = (rt.streamingByTask[taskId] ?? '') + delta
    } else {
      rt.streamingContent += delta
    }
    rt.isStreaming = true
    if (!rt.streamingStartTime) {
      rt.streamingStartTime = Date.now()
    }
    _updateStreamingFlag(id, true)
  }

  function taskStreamingText(taskId: string, targetId?: string): string {
    const rt = getRuntime(targetId)
    return rt?.streamingByTask[taskId] ?? ''
  }

  function clearStreamingState(targetId?: string, opts?: { preserveDraft?: boolean }) {
    const id = targetId ?? activeId.value
    if (!id) return
    const rt = ensureRuntime(id)
    rt.streamingContent = ''
    rt.streamingByTask = {}
    rt.isStreaming = false
    rt.isThinking = false
    rt.streamingStartTime = null
    rt.activeToolCalls = []
    rt.streamingImages = []
    rt.streamingFiles = []
    // completed tasks must not leak into the next turn's
    // TaskPlanCard. The reconnect path (preserveDraft) is safe: _applyDraft
    // restores tasks from the draft right after this runs.
    rt.tasks = []
    // The WS reconnect path passes preserveDraft: _reloadHistory → _applyDraft
    // runs right after and needs the draft to rebuild the interrupted-execution
    // recovery message. Deleting it first would silently destroy the only
    // record of the interruption .
    if (!opts?.preserveDraft) _clearDraft(id)
    _updateStreamingFlag(id, false)
  }

  function pushStreamingMessage(messageId: string, content?: string, isError = false, targetId?: string, opts?: { interrupted?: boolean }) {
    const id = targetId ?? activeId.value!
    const rt = ensureRuntime(id)
    // A main-stream stream_end must not wipe parallel task streams: capture
    // the flag BEFORE clearStreamingState clears streamingByTask .
    const hasParallelTasks = Object.keys(rt.streamingByTask).length > 0
    const msg: Message = {
      id: messageId || `assistant-${Date.now()}`,
      role: 'assistant',
      content: content ?? rt.streamingContent,
      // The snapshot must not carry tools still in running/preparing — this
      // message is final (stream ended), and a forever-spinning tool chip
      // would render beside it. An interrupted snapshot normalizes them to
      // 'interrupted' (the user's injection cut the step); a plain stream_end
      // to 'error', mirroring _applyDraft's recovery semantics.
      toolCalls: rt.activeToolCalls.length > 0
        ? rt.activeToolCalls.map((tc) => {
            const active = tc.status === 'running' || tc.status === 'preparing'
            if (!active) return tc
            if (opts?.interrupted) {
              return { ...tc, status: 'interrupted' as const }
            }
            return {
              ...tc,
              status: 'error' as const,
              output: { error: '工具调用未正常结束' },
            }
          })
        : undefined,
      images: rt.streamingImages.length > 0 ? [...rt.streamingImages] : undefined,
      attachments: rt.streamingFiles.length > 0 ? [...rt.streamingFiles] : undefined,
      modelTier: rt.currentModelTier ?? undefined,
      modelName: rt.currentModelName ?? undefined,
      isError: isError || undefined,
      interrupted: opts?.interrupted || undefined,
      timestamp: Date.now(),
    }
    rt.messages.push(msg)
    if (hasParallelTasks) {
      // Tasks still streaming: reset only the main-stream state, keep the
      // per-task buffers and running tool calls alive for their own
      // stream_end / tool_call_end events.
      rt.streamingContent = ''
      rt.isThinking = false
      rt.streamingStartTime = null
      _updateStreamingFlag(id, true)
      _clearDraft(id)
    } else if (opts?.interrupted) {
      // Interrupted snapshot: clear snapshotted content but keep the
      // streaming/thinking flags alive - the agent continues with the
      // injected instruction at the next step boundary.
      rt.streamingContent = ''
      rt.activeToolCalls = []
      rt.streamingImages = []
      rt.streamingFiles = []
      rt.streamingStartTime = null
      _updateStreamingFlag(id, true)
      _clearDraft(id)
    } else {
      clearStreamingState(id)
    }
  }

  function finalizeStreaming(messageId: string, taskId?: string, targetId?: string, opts?: { interrupted?: boolean }) {
    const id = targetId ?? activeId.value!
    const rt = ensureRuntime(id)
    if (taskId) {
      // Task stream end: clear the per-task buffer. The text was already
      // visible inside the TaskPlanCard; we don't push it as a standalone
      // message (it belongs to the task, not the main conversation thread).
      delete rt.streamingByTask[taskId]
      // If nothing else is streaming, stop the streaming indicator
      if (Object.keys(rt.streamingByTask).length === 0 && !rt.streamingContent) {
        stopStreaming(id)
      }
      return
    }
    pushStreamingMessage(messageId, undefined, false, id, opts)
  }

  function failStreaming(messageId: string, errorMessage: string, targetId?: string) {
    const id = targetId ?? activeId.value!
    const rt = ensureRuntime(id)
    for (const tc of rt.activeToolCalls) {
      if (tc.status === 'running' || tc.status === 'preparing') {
        tc.output = { error: errorMessage }
        tc.status = 'error'
      }
    }
    if (rt.streamingContent || rt.activeToolCalls.length > 0 || rt.streamingImages.length > 0 || rt.streamingFiles.length > 0) {
      pushStreamingMessage(messageId, rt.streamingContent || errorMessage, true, id)
    } else {
      rt.messages.push({
        id: messageId || `err-${Date.now()}`,
        role: 'assistant',
        content: errorMessage,
        isError: true,
        timestamp: Date.now(),
      })
      stopStreaming(id)
    }
  }

  function abortStreaming(reason = '工具调用已停止', targetId?: string) {
    const id = targetId ?? activeId.value!
    const rt = ensureRuntime(id)
    for (const tc of rt.activeToolCalls) {
      if (tc.status === 'running' || tc.status === 'preparing') {
        tc.output = { error: reason }
        tc.status = 'error'
      }
    }
    if (rt.streamingContent || rt.activeToolCalls.length > 0 || rt.streamingImages.length > 0 || rt.streamingFiles.length > 0) {
      pushStreamingMessage(`abort-${Date.now()}`, rt.streamingContent || reason, true, id)
    } else {
      stopStreaming(id)
    }
  }

  function addStreamingImages(images: ImageRecord[], targetId?: string) {
    const rt = ensureRuntime(targetId ?? activeId.value!)
    rt.streamingImages.push(...images)
  }

  // ── In-flight injection (user keeps typing while the agent runs) ──

  function registerInjectedMessage(optimisticId: string, content: string, targetId?: string) {
    const id = targetId ?? activeId.value
    if (!id) return
    const rt = ensureRuntime(id)
    rt.pendingInjected.push({ optimisticId, content, serverId: null })
  }

  function unregisterInjectedMessage(optimisticId: string, targetId?: string) {
    const id = targetId ?? activeId.value
    if (!id) return
    const rt = ensureRuntime(id)
    rt.pendingInjected = rt.pendingInjected.filter((p) => p.optimisticId !== optimisticId)
  }

  function markInputQueued(serverId: string | null, content: string, targetId?: string) {
    const id = targetId ?? activeId.value
    if (!id) return
    const rt = ensureRuntime(id)
    const pending = rt.pendingInjected.find((p) => p.serverId === null && p.content === content)
    if (pending) pending.serverId = serverId
  }

  function confirmInjected(serverId: string, content: string, targetId?: string) {
    const id = targetId ?? activeId.value
    if (!id) return
    const rt = ensureRuntime(id)
    const pending = rt.pendingInjected.find(
      (p) => (p.serverId !== null && p.serverId === serverId) || (p.serverId === null && p.content === content),
    )
    if (!pending) return
    // Replace the optimistic id with the server id and move the message to
    // the END of the list — after the interrupted snapshot, before the
    // continuing stream (the DB sequence matches: snapshot → injected user
    // message → next assistant stream).
    const idx = rt.messages.findIndex((m) => m.id === pending.optimisticId)
    if (idx >= 0) {
      const msg = rt.messages[idx]
      msg.id = serverId
      rt.messages.splice(idx, 1)
      rt.messages.push(msg)
    }
    rt.pendingInjected = rt.pendingInjected.filter((p) => p !== pending)
  }

  function rejectInjected(content: string, message: string, targetId?: string) {
    // input_rejected / input_not_processed: the message is settled without
    // the agent consuming it. Clear the pending entry and attach the
    // server's notice to the optimistic message — a user's words must never
    // vanish silently.
    const id = targetId ?? activeId.value
    if (!id) return
    const rt = ensureRuntime(id)
    const pending = rt.pendingInjected.find((p) => p.content === content)
    if (!pending) return
    const idx = rt.messages.findIndex((m) => m.id === pending.optimisticId)
    if (idx >= 0) {
      rt.messages[idx].content = `${rt.messages[idx].content}\n\n> ${message}`
    }
    rt.pendingInjected = rt.pendingInjected.filter((p) => p !== pending)
  }

  function addStreamingFiles(files: AttachmentRecord[], targetId?: string) {
    const rt = ensureRuntime(targetId ?? activeId.value!)
    rt.streamingFiles.push(...files)
  }

  function setTokens(used: number, budget: number, targetId?: string) {
    const rt = ensureRuntime(targetId ?? activeId.value!)
    rt.tokensUsed = used
    rt.tokenBudget = budget
  }

  function setContextUsage(usage: ContextUsage, targetId?: string) {
    const rt = ensureRuntime(targetId ?? activeId.value!)
    rt.contextUsage = usage
  }

  function setTasks(rawTasks: unknown, targetId?: string) {
    const id = targetId ?? activeId.value!
    const rt = ensureRuntime(id)
    const list = Array.isArray(rawTasks) ? rawTasks : []
    rt.tasks = mapDbTasks(list as DbTask[])
  }

  function updateTask(id: string, updates: Partial<AgentTask>, targetId?: string) {
    const rt = ensureRuntime(targetId ?? activeId.value!)
    const idx = rt.tasks.findIndex((t) => t.id === id)
    if (idx >= 0) {
      rt.tasks[idx] = { ...rt.tasks[idx], ...updates }
    }
  }

  function setLoadedKnowledge(slugs: string[], targetId?: string) {
    const rt = ensureRuntime(targetId ?? activeId.value!)
    rt.loadedKnowledge = slugs
  }

  function addToolCall(call: ToolCallRecord, targetId?: string) {
    if (!call.callId) return
    const id = targetId ?? activeId.value!
    const rt = ensureRuntime(id)
    const existing = rt.activeToolCalls.findIndex((c) => c.callId === call.callId)
    if (existing >= 0) {
      rt.activeToolCalls[existing] = { ...rt.activeToolCalls[existing], ...call }
    } else {
      rt.activeToolCalls.push(call)
    }
    rt.isStreaming = true
    _saveDraft(id)
    _updateStreamingFlag(id, true)
  }

  function upgradeToolCall(
    callId: string,
    input: Record<string, unknown>,
    extra?: { taskId?: string; currentStep?: string; nextStep?: string },
    targetId?: string,
  ) {
    const id = targetId ?? activeId.value!
    const rt = ensureRuntime(id)
    const idx = rt.activeToolCalls.findIndex((c) => c.callId === callId)
    if (idx >= 0) {
      rt.activeToolCalls[idx] = {
        ...rt.activeToolCalls[idx],
        input,
        status: 'running',
        ...(extra?.taskId !== undefined && { taskId: extra.taskId }),
        ...(extra?.currentStep !== undefined && { currentStep: extra.currentStep }),
        ...(extra?.nextStep !== undefined && { nextStep: extra.nextStep }),
      }
    } else {
      rt.activeToolCalls.push({
        callId,
        tool: '',
        input,
        status: 'running',
        ...(extra?.taskId !== undefined && { taskId: extra.taskId }),
        ...(extra?.currentStep !== undefined && { currentStep: extra.currentStep }),
        ...(extra?.nextStep !== undefined && { nextStep: extra.nextStep }),
      })
    }
    _saveDraft(id)
  }

  function completeToolCall(callId: string, output: Record<string, unknown>, status: ToolCallRecord['status'], targetId?: string) {
    const id = targetId ?? activeId.value!
    const rt = ensureRuntime(id)
    const idx = rt.activeToolCalls.findIndex((c) => c.callId === callId)
    if (idx >= 0) {
      rt.activeToolCalls[idx] = { ...rt.activeToolCalls[idx], output, status }
    }
    _saveDraft(id)
    _updateStreamingFlag(id, false)
  }

  function setModelInfo(tier: string, modelName: string, targetId?: string) {
    const rt = ensureRuntime(targetId ?? activeId.value!)
    rt.currentModelTier = tier
    rt.currentModelName = modelName
  }

  function addPendingPrompt(prompt: SelectionPrompt, targetId?: string) {
    const rt = ensureRuntime(targetId ?? activeId.value!)
    rt.pendingPrompts.push(prompt)
  }

  function resolvePrompt(promptId: string, targetId?: string) {
    const rt = getRuntime(targetId)
    if (rt) {
      rt.pendingPrompts = rt.pendingPrompts.filter((p) => p.promptId !== promptId)
    }
  }

  // ── Query helpers for WS dispatch ──────────────────────────────────

  function hasStreamingContent(targetId: string): boolean {
    const rt = runtimes.get(targetId)
    return !!rt && (!!rt.streamingContent || Object.keys(rt.streamingByTask).length > 0 || rt.activeToolCalls.length > 0 || rt.streamingImages.length > 0 || rt.streamingFiles.length > 0)
  }

  function getActiveToolCalls(targetId: string): ToolCallRecord[] {
    return runtimes.get(targetId)?.activeToolCalls ?? []
  }

  /** Apply a sync event from the server (WS reconnect mid-stream). */
  function applySync(targetId: string, sync: { streamingContent: string; toolCalls: ToolCallRecord[] }) {
    const rt = ensureRuntime(targetId)
    // Only apply if we don't already have live streaming content (avoid
    // overwriting deltas that arrived between connect and sync).
    if (!rt.streamingContent && sync.streamingContent) {
      rt.streamingContent = sync.streamingContent
      rt.isStreaming = true
      rt.isThinking = false
      if (!rt.streamingStartTime) {
        rt.streamingStartTime = Date.now()
      }
    }
    if (sync.toolCalls?.length && !rt.activeToolCalls.length) {
      rt.activeToolCalls = sync.toolCalls
    }
    // Empty sync (reconnect after the turn already finished server-side)
    // must NOT re-arm the streaming flag — nothing would ever clear it and
    // the conversation would show "running" forever in the tree.
    if (sync.streamingContent || sync.toolCalls?.length) {
      _updateStreamingFlag(targetId, true)
    }
  }

  // ── Lifecycle ─────────────────────────────────────────────────────

  function reset() {
    activeId.value = null
    runtimes.clear()
    for (const key of Object.keys(streamingIds)) delete streamingIds[key]
    pendingOnboardingMessage.value = null
  }

  function removeRuntime(id: string) {
    runtimes.delete(id)
    delete streamingIds[id]
    try { localStorage.removeItem(`agents-universe:draft:${id}`) } catch { /* ignore */ }
  }

  return {
    conversationId,
    messages,
    streamingContent,
    isThinking,
    isStreaming,
    streamingStartTime,
    tokensUsed,
    tokenBudget,
    contextUsage,
    tasks,
    loadedKnowledge,
    activeToolCalls,
    streamingImages,
    currentModelTier,
    currentModelName,
    pendingPrompts,
    pendingOnboardingMessage,
    streamingIds,
    startThinking,
    stopThinking,
    stopStreaming,
    clearStreamingState,
    pushStreamingMessage,
    failStreaming,
    abortStreaming,
    setConversationId,
    startConversation,
    loadHistory,
    addMessage,
    removeMessage,
    appendDelta,
    finalizeStreaming,
    taskStreamingText,
    addStreamingImages,
    addStreamingFiles,
    registerInjectedMessage,
    unregisterInjectedMessage,
    markInputQueued,
    confirmInjected,
    rejectInjected,
    setTokens,
    setContextUsage,
    setTasks,
    updateTask,
    setLoadedKnowledge,
    addToolCall,
    upgradeToolCall,
    completeToolCall,
    setModelInfo,
    addPendingPrompt,
    resolvePrompt,
    hasStreamingContent,
    getActiveToolCalls,
    applySync,
    reset,
    removeRuntime,
    getSavedConversationId,
    clearProjectStorage,
  }
})
