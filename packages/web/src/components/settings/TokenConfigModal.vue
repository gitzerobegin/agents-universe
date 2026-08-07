<template>
  <Teleport to="body">
    <div class="modal-overlay" @click.self="emit('close')">
      <div class="modal-dialog token-config-modal">
        <div class="modal-header">
          <div class="modal-header-left">
            <span class="modal-header-icon">
              <KeyRound :size="18" />
            </span>
            <h2 class="modal-title">密钥与集成配置</h2>
          </div>
          <button class="modal-close" @click="emit('close')">
            <X :size="16" />
          </button>
        </div>

        <p class="modal-hint">配置 LLM 和外部服务的 API 密钥，数据加密存储</p>

        <div class="token-tabs">
          <button
            v-for="tab in tabs"
            :key="tab.id"
            class="token-tab"
            :class="{ active: activeTab === tab.id }"
            @click="activeTab = tab.id"
          >{{ tab.label }}</button>
        </div>

        <!-- LLM Models -->
        <div v-if="activeTab === 'llm'" class="token-section">
          <!-- System default (read-only) -->
          <div v-if="systemDefault" class="token-service-row system-default-row">
            <div class="token-service-header">
              <Zap :size="16" class="token-service-icon" />
              <div class="token-service-info">
                <span class="token-service-label">{{ systemDefault.model_id }} Default</span>
                <span class="token-service-sub">系统默认模型（OpenAI 兼容）</span>
              </div>
              <span class="token-hint-badge system-badge">系统</span>
            </div>
          </div>

          <!-- User model configs -->
          <div
            v-for="cfg in userConfigs"
            :key="cfg.config_id"
            class="token-service-row"
          >
            <div class="token-service-header">
              <component :is="providerIcon(cfg.provider)" :size="16" class="token-service-icon" />
              <div class="token-service-info">
                <span class="token-service-label">{{ cfg.model_id }}</span>
                <span class="token-service-sub">{{ providerLabel(cfg.provider) }}</span>
              </div>
              <span v-if="cfg.key_hint" class="token-hint-badge">{{ cfg.key_hint }}</span>
            </div>

            <div v-if="editForms[cfg.config_id]" class="token-edit-block">
              <input
                v-model="editForms[cfg.config_id].model_id"
                class="input"
                placeholder="模型 ID"
              />
              <div class="token-url-row">
                <input
                  v-model="editForms[cfg.config_id].api_key"
                  class="input token-url-input"
                  type="password"
                  :placeholder="cfg.key_hint ? '已配置，留空保持不变' : 'API Key'"
                />
              </div>
              <div class="token-url-row">
                <input
                  v-model="editForms[cfg.config_id].base_url"
                  class="input token-url-input"
                  :placeholder="'Base URL（可选）'"
                />
              </div>
              <div class="token-row-actions">
                <button class="btn-sm" @click="saveConfig(cfg.config_id)" :disabled="saving === cfg.config_id">
                  {{ saving === cfg.config_id ? '保存中…' : '保存' }}
                </button>
                <button class="btn-sm secondary" @click="testConfig(cfg.config_id)" :disabled="testing === cfg.config_id">
                  {{ testing === cfg.config_id ? '测试中…' : '测试' }}
                </button>
                <button class="btn-sm danger" @click="deleteConfig(cfg.config_id)" :disabled="saving === cfg.config_id">
                  删除
                </button>
                <span v-if="messages[cfg.config_id]" class="token-inline-msg" :class="messages[cfg.config_id].ok ? 'success' : 'error'">
                  {{ messages[cfg.config_id].ok ? '✓' : '✗' }} {{ messages[cfg.config_id].text }}
                </span>
              </div>
            </div>
          </div>

          <!-- Empty state -->
          <div v-if="!userConfigs.length && !systemDefault" class="token-empty-state">
            未配置任何模型，点击下方按钮添加
          </div>

          <!-- Add model button -->
          <div class="token-add-section">
            <div v-if="showAddForm" class="token-add-form">
              <select v-model="newProvider" class="input">
                <option value="" disabled>选择厂商类型</option>
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
                <option value="azure_openai">Azure OpenAI</option>
                <option value="google_gemini">Google Gemini</option>
              </select>
              <input v-model="newModelId" class="input" placeholder="模型 ID（如 gpt-4o）" />
              <input v-model="newApiKey" class="input" type="password" placeholder="API Key" />
              <input v-model="newBaseUrl" class="input" placeholder="Base URL（可选）" />
              <div class="token-row-actions">
                <button class="btn-sm" @click="addConfig" :disabled="!newProvider || !newModelId || saving === '__new__'">
                  {{ saving === '__new__' ? '添加中…' : '添加' }}
                </button>
                <button class="btn-sm secondary" @click="testNewConfig" :disabled="!newProvider || !newModelId || !newApiKey || testing === '__new__'">
                  {{ testing === '__new__' ? '测试中…' : '测试' }}
                </button>
                <button class="btn-sm secondary" @click="showAddForm = false">取消</button>
                <span v-if="messages['__new__']" class="token-inline-msg" :class="messages['__new__'].ok ? 'success' : 'error'">
                  {{ messages['__new__'].ok ? '✓' : '✗' }} {{ messages['__new__'].text }}
                </span>
              </div>
            </div>
            <button v-else class="btn-sm add-model-btn" @click="showAddForm = true">
              + 添加模型
            </button>
          </div>
        </div>

        <!-- Integrations -->
        <div v-else-if="activeTab === 'integrations'" class="token-section">
          <div
            v-for="svc in integrationServices"
            :key="svc.key"
            class="token-service-row"
          >
            <div class="token-service-header">
              <component :is="svc.icon" :size="16" class="token-service-icon" />
              <div class="token-service-info">
                <span class="token-service-label">{{ svc.label }}</span>
                <span class="token-service-sub">{{ svc.description }}</span>
              </div>
              <span v-if="savedKeys[svc.key]" class="token-hint-badge">{{ savedKeys[svc.key] }}</span>
            </div>

            <div class="token-edit-block">
              <input
                v-model="formValues[svc.key]"
                class="input"
                :type="svc.sensitive === false ? 'text' : 'password'"
                :placeholder="savedKeys[svc.key] ? '已配置，留空保持不变' : svc.placeholder"
              />
              <div v-if="svc.extraFields" v-for="field in svc.extraFields" :key="field.key" class="token-url-row">
                <input
                  v-model="formValues[field.key]"
                  class="input token-url-input"
                  :type="field.sensitive === false ? 'text' : 'password'"
                  :placeholder="savedKeys[field.key] ? '已配置' : field.placeholder"
                />
                <span class="token-url-hint">{{ field.label }}</span>
              </div>
              <div class="token-row-actions">
                <button class="btn-sm" @click="saveIntegration(svc)" :disabled="saving === svc.key">
                  {{ saving === svc.key ? '保存中…' : '保存' }}
                </button>
                <button class="btn-sm secondary" @click="testService(svc.key)" :disabled="testing === svc.key">
                  {{ testing === svc.key ? '测试中…' : '测试' }}
                </button>
                <span v-if="messages[svc.key]" class="token-inline-msg" :class="messages[svc.key].ok ? 'success' : 'error'">
                  {{ messages[svc.key].ok ? '✓' : '✗' }} {{ messages[svc.key].text }}
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted, watch } from 'vue'
import { KeyRound, X, Cpu, Zap, Cloud, GitBranch, BookOpen, Globe, Sparkles } from 'lucide-vue-next'
import { apiFetch } from '@/api/client'
import { modelConfigsApi } from '@/api/modelConfigs'
import { useAgentStore } from '@/stores/agent'

const emit = defineEmits<{ close: [] }>()
const agentStore = useAgentStore()

const activeTab = ref<'llm' | 'integrations'>('llm')
const tabs = [
  { id: 'llm' as const, label: 'LLM 模型' },
  { id: 'integrations' as const, label: '外部集成' },
]

// ── LLM Model Configs ──────────────────────────────────────────────

const systemDefault = computed(() => agentStore.modelConfigs.find(c => c.is_system) ?? null)
const userConfigs = computed(() => agentStore.modelConfigs.filter(c => !c.is_system))

const editForms = reactive<Record<string, { model_id: string; api_key: string; base_url: string }>>({})

function initEditForms() {
  for (const cfg of userConfigs.value) {
    if (!editForms[cfg.config_id]) {
      editForms[cfg.config_id] = {
        model_id: cfg.model_id,
        api_key: '',
        base_url: cfg.base_url ?? '',
      }
    }
  }
}

watch(userConfigs, initEditForms, { immediate: true })

function providerIcon(provider: string) {
  switch (provider) {
    case 'anthropic': return Cpu
    case 'openai': return Zap
    case 'azure_openai': return Cloud
    case 'google_gemini': return Sparkles
    default: return Zap
  }
}

function providerLabel(provider: string) {
  switch (provider) {
    case 'anthropic': return 'Anthropic (Claude)'
    case 'openai': return 'OpenAI'
    case 'azure_openai': return 'Azure OpenAI'
    case 'google_gemini': return 'Google Gemini'
    default: return provider
  }
}

const saving = ref<string | null>(null)
const testing = ref<string | null>(null)
const messages = reactive<Record<string, { ok: boolean; text: string }>>({})

async function saveConfig(configId: string) {
  saving.value = configId
  delete messages[configId]
  try {
    const form = editForms[configId]
    const body: Record<string, string> = {}
    if (form.model_id) body.model_id = form.model_id
    if (form.api_key) body.api_key = form.api_key
    if (form.base_url !== undefined) body.base_url = form.base_url
    await agentStore.updateModelConfig(configId, body)
    form.api_key = ''
    messages[configId] = { ok: true, text: '已保存' }
  } catch (e) {
    messages[configId] = { ok: false, text: e instanceof Error ? e.message : '保存失败' }
  } finally {
    saving.value = null
  }
}

async function testConfig(configId: string) {
  testing.value = configId
  delete messages[configId]
  try {
    const res = await modelConfigsApi.test(configId)
    messages[configId] = res.ok
      ? { ok: true, text: '连接成功' }
      : { ok: false, text: res.error || '连接失败' }
  } catch (e) {
    messages[configId] = { ok: false, text: e instanceof Error ? e.message : '测试失败' }
  } finally {
    testing.value = null
  }
}

async function deleteConfig(configId: string) {
  saving.value = configId
  delete messages[configId]
  try {
    await agentStore.removeModelConfig(configId)
    delete editForms[configId]
  } catch (e) {
    messages[configId] = { ok: false, text: e instanceof Error ? e.message : '删除失败' }
  } finally {
    saving.value = null
  }
}

// ── Add New Model ──────────────────────────────────────────────────

const showAddForm = ref(false)
const newProvider = ref('')
const newModelId = ref('')
const newApiKey = ref('')
const newBaseUrl = ref('')

async function addConfig() {
  saving.value = '__new__'
  delete messages['__new__']
  try {
    const created = await agentStore.addModelConfig({
      provider: newProvider.value,
      model_id: newModelId.value,
      api_key: newApiKey.value || undefined,
      base_url: newBaseUrl.value || undefined,
    })
    editForms[created.config_id] = {
      model_id: created.model_id,
      api_key: '',
      base_url: created.base_url ?? '',
    }
    newProvider.value = ''
    newModelId.value = ''
    newApiKey.value = ''
    newBaseUrl.value = ''
    showAddForm.value = false
    messages['__new__'] = { ok: true, text: '已添加' }
  } catch (e) {
    messages['__new__'] = { ok: false, text: e instanceof Error ? e.message : '添加失败' }
  } finally {
    saving.value = null
  }
}

async function testNewConfig() {
  testing.value = '__new__'
  delete messages['__new__']
  try {
    const res = await modelConfigsApi.testConnection({
      provider: newProvider.value,
      model_id: newModelId.value,
      api_key: newApiKey.value,
      base_url: newBaseUrl.value || undefined,
    })
    messages['__new__'] = res.ok
      ? { ok: true, text: '连接成功' }
      : { ok: false, text: res.error || '连接失败' }
  } catch (e) {
    messages['__new__'] = { ok: false, text: e instanceof Error ? e.message : '测试失败' }
  } finally {
    testing.value = null
  }
}

// ── Integrations (unchanged) ───────────────────────────────────────

interface ExtraField { key: string; label: string; placeholder: string; sensitive?: boolean }
interface IntegrationService { key: string; label: string; description: string; icon: any; placeholder: string; sensitive?: boolean; extraFields?: ExtraField[] }

const integrationServices: IntegrationService[] = [
  { key: 'git', label: 'GitHub / Git', description: 'Personal Access Token', icon: GitBranch, placeholder: 'ghp_...' },
  { key: 'jira', label: 'Jira', description: 'Atlassian Bearer Token', icon: BookOpen, placeholder: 'Bearer Token' },
  { key: 'confluence', label: 'Confluence', description: '与 Jira 共用 Atlassian Token', icon: Globe, placeholder: 'Bearer Token' },
]

const savedKeys = reactive<Record<string, string>>({})
const formValues = reactive<Record<string, string>>({})

async function loadIntegrationTokens() {
  try {
    const data = await apiFetch<Array<{ service_key: string; key_hint: string }>>('/api/tokens')
    for (const t of data) {
      if (!['anthropic', 'openai', 'azure_openai', 'google_gemini'].includes(t.service_key.split(':')[0])) {
        savedKeys[t.service_key] = t.key_hint
      }
    }
  } catch { /* ignore */ }
}

async function saveIntegration(svc: IntegrationService) {
  saving.value = svc.key
  delete messages[svc.key]
  try {
    if (formValues[svc.key]) {
      const res = await apiFetch<{ key_hint: string }>(`/api/tokens/${svc.key}`, {
        method: 'PUT',
        body: JSON.stringify({ value: formValues[svc.key] }),
      })
      savedKeys[svc.key] = res.key_hint
      formValues[svc.key] = ''
    }
    if (svc.extraFields) {
      for (const field of svc.extraFields) {
        if (formValues[field.key]) {
          const res = await apiFetch<{ key_hint: string }>(`/api/tokens/${field.key}`, {
            method: 'PUT',
            body: JSON.stringify({ value: formValues[field.key] }),
          })
          savedKeys[field.key] = res.key_hint
          formValues[field.key] = ''
        }
      }
    }
    messages[svc.key] = { ok: true, text: '已保存' }
  } catch (e) {
    messages[svc.key] = { ok: false, text: e instanceof Error ? e.message : '保存失败' }
  } finally {
    saving.value = null
  }
}

async function testService(key: string) {
  testing.value = key
  delete messages[key]
  try {
    const svc = integrationServices.find(s => s.key === key)
    if (svc && formValues[svc.key]) {
      await saveIntegration(svc)
      if (messages[svc.key] && !messages[svc.key].ok) return
    } else if (!savedKeys[key]) {
      messages[key] = { ok: false, text: '请先填写并保存 Token' }
      return
    }
    const res = await apiFetch<{ ok: boolean; error?: string }>(`/api/tokens/${key}/test`, { method: 'POST' })
    messages[key] = res.ok
      ? { ok: true, text: '连接成功' }
      : { ok: false, text: res.error || '连接失败' }
  } catch (e) {
    messages[key] = { ok: false, text: e instanceof Error ? e.message : '测试失败' }
  } finally {
    testing.value = null
  }
}

// ── Lifecycle ──────────────────────────────────────────────────────

function onKeydown(e: KeyboardEvent) { if (e.key === 'Escape') emit('close') }

onMounted(async () => {
  await agentStore.fetchModelConfigs()
  initEditForms()
  loadIntegrationTokens()
  document.addEventListener('keydown', onKeydown)
})
onUnmounted(() => document.removeEventListener('keydown', onKeydown))
</script>

<style scoped>
.system-default-row {
  opacity: 0.8;
  border-left: 3px solid var(--accent);
}
.system-badge {
  background: var(--accent);
  color: #fff;
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 4px;
}
.token-empty-state {
  padding: 24px;
  text-align: center;
  color: var(--text-muted);
}
.token-add-section {
  padding: 12px 16px;
  border-top: 1px solid var(--border);
}
.token-add-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.add-model-btn {
  width: 100%;
}
.btn-sm.danger {
  color: var(--danger);
  border-color: var(--danger);
}
.btn-sm.danger:hover {
  background: var(--danger);
  color: #fff;
}
</style>
