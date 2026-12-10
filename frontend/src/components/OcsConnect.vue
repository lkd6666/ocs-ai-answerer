<template>
  <div class="ocs-page">
    <div class="page-intro">
      <div><h1>OCS 接入</h1><p>管理答题令牌，查看用量并为各设备导出题库配置。</p></div>
      <div class="button-row">
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新统计</el-button>
        <el-button type="primary" :icon="Plus" @click="editToken()">新建令牌</el-button>
      </div>
    </div>

    <el-alert v-if="error" :title="error" type="error" :closable="false" class="page-error" />

    <div class="usage-grid">
      <section class="panel usage-card">
        <h2>启用令牌</h2>
        <strong>{{ formatNumber(summary.enabled) }}<small> / {{ formatNumber(tokens.length) }}</small></strong>
      </section>
      <section class="panel usage-card">
        <h2>累计请求</h2>
        <strong>{{ formatNumber(summary.requests) }}</strong>
        <span>{{ formatNumber(summary.successes) }} 成功 · {{ formatNumber(summary.failures) }} 失败</span>
      </section>
      <section class="panel usage-card">
        <h2>模型 Token 用量</h2>
        <strong>{{ formatUsage(summary.total) }}</strong>
        <span>{{ formatUsage(summary.input) }} 输入 · {{ formatUsage(summary.output) }} 输出</span>
      </section>
    </div>

    <section v-loading="loading" class="panel token-panel">
      <div class="panel-head">
        <h2>答题令牌</h2>
        <a href="https://github.com/ocsjs/ocsjs/releases/latest" target="_blank" rel="noreferrer">OCS 最新版 ↗</a>
      </div>
      <el-table :data="tokens" :tooltip-options="tooltipOptions" empty-text="暂无令牌，点击「新建令牌」开始接入。">
        <el-table-column label="名称" min-width="155" show-overflow-tooltip>
          <template #default="{ row }"><strong>{{ row.name }}</strong></template>
        </el-table-column>
        <el-table-column label="状态" min-width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="调用次数" min-width="130">
          <template #default="{ row }">
            <span class="cell-value">{{ formatNumber(row.requests) }}</span>
            <small>{{ formatNumber(row.successes) }} 成功 · {{ formatNumber(row.failures) }} 失败</small>
          </template>
        </el-table-column>
        <el-table-column label="模型 Tokens" min-width="135">
          <template #default="{ row }">
            <span class="cell-value">{{ formatUsage(row.total_tokens) }}</span>
            <small>{{ formatUsage(row.input_tokens) }} 入 · {{ formatUsage(row.output_tokens) }} 出</small>
          </template>
        </el-table-column>
        <el-table-column label="最近使用" min-width="148">
          <template #default="{ row }"><small>{{ formatTime(row.last_used_at) }}</small></template>
        </el-table-column>
        <el-table-column label="操作" min-width="183">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button link type="primary" :disabled="!row.enabled" @click="openConfig(row)">配置</el-button>
              <el-button link @click="editToken(row)">编辑</el-button>
              <el-button link type="danger" @click="deleteToken(row)">删除</el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <section class="panel instructions">
      <div class="panel-head"><h2>在 OCS 中使用</h2></div>
      <ol>
        <li>点击对应令牌的「配置」，复制 JSON 并粘贴到 OCS 的题库配置。</li>
        <li>允许脚本管理器访问服务地址。使用 OCS 5.8.1 时，开启「图片题优化」即可提交图片和图文位置。</li>
      </ol>
    </section>

    <el-dialog v-model="editorOpen" :title="editing ? '编辑答题令牌' : '新建答题令牌'" width="460px" destroy-on-close
      :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
      <el-alert v-if="editorError" :title="editorError" type="error" :closable="false" class="dialog-error" />
      <el-form id="answer-token-form" label-position="top" @submit.prevent="saveToken">
        <el-form-item label="令牌名称">
          <el-input v-model="draft.name" placeholder="例如 家里电脑" maxlength="60" />
        </el-form-item>
        <el-checkbox v-model="draft.enabled">启用令牌</el-checkbox>
        <el-checkbox v-if="editing" v-model="draft.rotate">更换令牌</el-checkbox>

        <Transition name="reveal">
          <div v-if="!editing || draft.rotate" class="reveal-content">
            <div>
              <el-form-item label="令牌值（可选）" class="token-value-field">
                <el-input v-model="draft.token" type="password" show-password autocomplete="new-password" maxlength="256"
                  placeholder="留空自动生成" />
              </el-form-item>
              <p class="hint">{{ editing ? '更换后需要更新使用旧令牌的 OCS 配置。' : '自定义令牌可用字母、数字和英文符号，长度至少 16 个字符。' }}</p>
            </div>
          </div>
        </Transition>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="editorOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" native-type="submit" form="answer-token-form">{{ editing ? '保存' : '创建令牌' }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="configOpen" title="题库配置" width="580px" destroy-on-close @closed="clearConfigDraft"
      :close-on-click-modal="!exporting" :close-on-press-escape="!exporting" :show-close="!exporting">
      <p v-if="selectedToken" class="selected-token"><span>答题令牌</span> <strong>{{ selectedToken.name }}</strong></p>
      <el-alert v-if="configError" :title="configError" type="error" :closable="false" class="dialog-error" />
      <el-form id="ocs-export-form" label-position="top" :disabled="exporting" @submit.prevent="exportConfig(true)">
        <div class="field-grid">
          <el-form-item label="题库名称">
            <el-input v-model="configName" maxlength="80" />
          </el-form-item>
          <el-form-item label="服务地址">
            <el-input v-model="baseUrl" placeholder="http://127.0.0.1:5000" />
          </el-form-item>
        </div>
        <el-form-item label="令牌值">
          <el-input v-model="configSecret" type="password" show-password autocomplete="off"
            :placeholder="hasSavedSecret ? '' : '输入此令牌的值'" />
        </el-form-item>
        <p v-if="!hasSavedSecret" class="hint">若忘记原有令牌，可在「编辑」中更换。</p>
      </el-form>
      <Transition name="reveal">
        <div v-if="preview" class="reveal-content">
          <div class="config-preview">
            <label for="ocs-json">题库配置 JSON</label>
            <textarea id="ocs-json" :value="preview" readonly spellcheck="false"></textarea>
          </div>
        </div>
      </Transition>
      <template #footer>
        <el-button :disabled="exporting" @click="preview ? preview = '' : exportConfig(false)">{{ preview ? '隐藏 JSON' : '查看 JSON' }}</el-button>
        <el-button type="primary" native-type="submit" form="ocs-export-form" :icon="CopyDocument" :loading="exporting">复制 OCS 配置</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { CopyDocument, Plus, Refresh } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api, { errorMessage } from '../utils/axios'
import { getAnswerToken, saveAnswerToken, removeAnswerToken } from '../utils/auth'
import { copyText } from '../utils/copy'

const tokens = ref([])
const loading = ref(false)
const error = ref('')
const tooltipOptions = { popperClass: 'workspace-tooltip' }
const sumUsage = (total, value) => value == null ? total : (total ?? 0) + value
const summary = computed(() => tokens.value.reduce((total, token) => {
  total.enabled += Number(token.enabled)
  total.requests += token.requests
  total.successes += token.successes
  total.failures += token.failures
  total.input = sumUsage(total.input, token.input_tokens)
  total.output = sumUsage(total.output, token.output_tokens)
  total.total = sumUsage(total.total, token.total_tokens)
  return total
}, { enabled: 0, requests: 0, successes: 0, failures: 0, input: null, output: null, total: null }))

const numberFormat = new Intl.NumberFormat('zh-CN')
const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'short' })
const formatNumber = value => numberFormat.format(value ?? 0)
const formatUsage = value => value == null ? '—' : numberFormat.format(value)
const formatTime = value => value ? dateFormat.format(new Date(value)) : '尚未使用'

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const { data } = await api.get('/api/auth/answer-tokens')
    tokens.value = data.tokens
  } catch (failure) {
    error.value = errorMessage(failure)
  } finally {
    loading.value = false
  }
}

const editorOpen = ref(false)
const editing = ref(null)
const draft = ref({})
const editorError = ref('')
const saving = ref(false)

function editToken(row = null) {
  editing.value = row
  draft.value = { name: row?.name || '', enabled: row?.enabled ?? true, rotate: false, token: '' }
  editorError.value = ''
  editorOpen.value = true
}

async function saveToken() {
  if (saving.value) return
  editorError.value = ''
  const name = draft.value.name.trim()
  if (!name) {
    editorError.value = '请输入令牌名称'
    return
  }
  const isNew = !editing.value
  const payload = { name, enabled: draft.value.enabled }
  if (isNew || draft.value.rotate) payload.token = draft.value.token.trim()
  saving.value = true
  try {
    const { data } = isNew
      ? await api.post('/api/auth/answer-tokens', payload)
      : await api.patch('/api/auth/answer-tokens/' + encodeURIComponent(editing.value.id), payload)
    if (data.token) saveAnswerToken(data.answer_token.id, data.token)
    editorOpen.value = false
    draft.value.token = ''
    ElMessage.success(isNew ? '答题令牌已创建' : '答题令牌已更新')
    await load()
  } catch (failure) {
    editorError.value = errorMessage(failure)
  } finally {
    saving.value = false
  }
}

async function deleteToken(row) {
  try {
    await ElMessageBox.confirm('删除后该令牌将失效，其累计统计也会被清除。', '删除 ' + row.name, {
      confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning',
    })
  } catch { return }

  try {
    await api.delete('/api/auth/answer-tokens/' + encodeURIComponent(row.id))
    removeAnswerToken(row.id)
    configDrafts.delete(row.id)
    ElMessage.success('答题令牌已删除')
    await load()
  } catch (failure) {
    error.value = errorMessage(failure)
  }
}

const serviceOrigin = new URL(window.location.origin)
if (import.meta.env.DEV) serviceOrigin.port = '5000'
const configDrafts = new Map()
const selectedToken = ref(null)
const configOpen = ref(false)
const configSecret = ref('')
const hasSavedSecret = ref(false)
const baseUrl = ref('')
const configName = ref('')
const configError = ref('')
const preview = ref('')
const exporting = ref(false)

watch([configSecret, baseUrl, configName], () => { preview.value = ''; configError.value = '' })

function openConfig(row) {
  selectedToken.value = row
  configSecret.value = getAnswerToken(row.id)
  hasSavedSecret.value = Boolean(configSecret.value)
  const saved = configDrafts.get(row.id)
  baseUrl.value = saved?.baseUrl || serviceOrigin.origin
  configName.value = saved?.name || 'OCS AI 题库'
  configOpen.value = true
}

function clearConfigDraft() {
  selectedToken.value = null
  configSecret.value = ''
  preview.value = ''
  configError.value = ''
}

async function exportConfig(copy) {
  if (exporting.value || !selectedToken.value) return
  configError.value = ''
  const token = configSecret.value.trim()
  if (!token) {
    configError.value = '请输入此答题令牌的值'
    return
  }
  const id = selectedToken.value.id
  const base = baseUrl.value.trim()
  const name = configName.value.trim()
  exporting.value = true
  try {
    const { data } = await api.post('/api/ocs/config', { token_id: id, token, base_url: base, name })
    saveAnswerToken(id, token)
    configDrafts.set(id, { baseUrl: base, name })
    if (!configOpen.value || selectedToken.value?.id !== id) return
    hasSavedSecret.value = true
    const json = JSON.stringify(data.config, null, 2)
    if (copy) {
      try {
        await copyText(json)
        ElMessage.success('已复制 OCS 配置')
      } catch {
        preview.value = json
        ElMessage.warning('请从预览手动复制配置')
      }
    } else {
      preview.value = json
    }
  } catch (failure) {
    if (selectedToken.value?.id === id) configError.value = errorMessage(failure)
  } finally {
    exporting.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.page-error, .dialog-error { margin-bottom: 14px; }
.usage-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-bottom: 15px; }
.usage-card { padding: 17px 20px; display: grid; align-content: start; gap: 4px; }
.usage-card h2 { font-size: 13px; font-weight: 600; color: var(--muted); }
.usage-card strong { font: 700 28px/1.18 'DM Sans', sans-serif; }
.usage-card small, .usage-card span { color: var(--muted); font-size: 12px; }
.token-panel { padding-bottom: 14px; }
.token-panel .panel-head { margin-bottom: 10px; }
.token-panel :deep(.el-table) { --el-table-header-bg-color: var(--canvas); }
.cell-value { display: block; font-weight: 650; font-variant-numeric: tabular-nums; }
:deep(.el-table) small { color: var(--muted); }
.row-actions { display: flex; align-items: center; gap: 13px; }
.row-actions .el-button + .el-button { margin-left: 0; }
.instructions { margin-top: 15px; }
.instructions ol { padding-left: 20px; margin: 0; color: var(--muted); }
.instructions li + li { margin-top: 5px; }
.token-value-field { margin: 11px 0 0; }
.selected-token { overflow-wrap: anywhere; margin: 0 0 15px; }
.selected-token span { color: var(--muted); margin-right: 5px; }
.config-preview { padding-top: 12px; }
.config-preview label { display: block; margin-bottom: 6px; font-size: 13px; font-weight: 650; }
.config-preview textarea {
  width: 100%; min-height: 160px; max-height: 35dvh; resize: vertical; padding: 11px;
  color: var(--ink); background: var(--canvas); border: 1px solid var(--line);
  border-radius: var(--radius-control); font: 12px/1.5 var(--mono);
}
@media (max-width: 640px) {
  .usage-grid { grid-template-columns: repeat(auto-fit, minmax(136px, 1fr)); gap: 8px; }
  .usage-card { padding: 12px; }
  .usage-card strong { font-size: 23px; }
}
</style>
