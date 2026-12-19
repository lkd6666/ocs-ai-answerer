<template>
  <div>
    <div class="page-intro">
      <div><h1>模型管理</h1><p>设置模型的输入能力和思考参数，测试调用并配置答题顺序。</p></div>
      <el-button tag="router-link" :to="addModelsPage" type="primary" :icon="Plus">添加模型</el-button>
    </div>

    <div class="model-tabs" aria-label="模型管理页面">
      <RouterLink :to="modelsPage()" :class="{ active: tab === 'models' }">模型列表 <span>{{ modelList.length }}</span></RouterLink>
      <RouterLink :to="modelsPage('routing')" :class="{ active: tab === 'routing' }">题型路由</RouterLink>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="model-error" />

    <section v-if="tab === 'models'" v-loading="loading" class="panel model-panel">
      <div class="model-toolbar">
        <el-input v-model="search" :prefix-icon="Search" clearable placeholder="搜索模型名称或标识" aria-label="搜索模型" />
        <el-select v-model="providerFilter" aria-label="筛选供应商">
          <el-option label="全部供应商" value="all" />
          <el-option v-for="provider in providerList" :key="provider.id" :label="provider.name" :value="provider.id" />
        </el-select>
        <el-select v-model="filter" aria-label="筛选模型状态">
          <el-option label="全部状态" value="all" />
          <el-option label="可用模型" value="ready" />
          <el-option label="暂不可用" value="unavailable" />
        </el-select>
      </div>

      <div v-if="filteredModels.length" class="model-list">
        <article v-for="model in filteredModels" :key="model.id" class="model-row">
          <span class="model-icon"><el-icon><component :is="model.is_multimodal ? Picture : Cpu" /></el-icon></span>
          <div class="model-identity">
            <div class="model-title">
              <h2>{{ model.name }}</h2>
              <span v-if="model.is_builtin" class="model-label">预设</span>
            </div>
            <code>{{ model.model_name }}</code>
            <span class="model-provider">{{ model.provider_name || '未关联供应商' }}</span>
          </div>
          <div class="model-capabilities">
            <span class="model-label">{{ model.is_multimodal ? '文本 + 图片' : '文本' }}</span>
            <span v-if="model.supports_reasoning" class="model-label">思考</span>
          </div>
          <span :class="['model-status', model.status.tone]"><i></i>{{ model.status.label }}</span>
          <div class="model-actions">
            <button class="text-button" @click="editModel(model)">编辑</button>
            <button class="text-button" :disabled="!canTest(model)" @click="openTest(model)">测试</button>
            <button class="icon-button remove" :aria-label="'删除 ' + model.name" title="删除模型" @click="removeModel(model)"><el-icon><Delete /></el-icon></button>
          </div>
        </article>
      </div>
      <el-empty v-else-if="!loading && !error" :description="modelList.length ? '没有符合条件的模型' : '在供应商页面为同一连接添加多个模型'" :image-size="85" />
    </section>

    <section v-else class="panel routing-panel" v-loading="loading">
      <div class="panel-head routing-head">
        <div>
          <h2>题型路由</h2>
          <p>所有题型在同一页配置。选择顺序就是调用优先级，前一个模型失败后会自动尝试下一个。</p>
        </div>
        <div class="routing-actions">
          <el-button plain :disabled="!modelList.length" @click="autoConfigureRoutes">按能力填充空白项</el-button>
          <el-button type="primary" :loading="savingRoute" @click="saveAllRoutes">保存全部路由</el-button>
        </div>
      </div>
      <p class="routing-note">文本题可选择任意可用模型，图片题只显示支持图片输入的模型。需要备用模型时，在同一个选择框里继续选择即可。</p>

      <div class="routing-grid">
        <article v-for="type in types" :key="type.id" class="routing-card">
          <div class="routing-card-head">
            <div>
              <h3>{{ type.label }}</h3>
              <span>{{ routing[type.id].models.length ? `${routing[type.id].models.length} 个模型` : '未配置' }}</span>
            </div>
            <el-checkbox v-model="routing[type.id].enable_reasoning">启用思考</el-checkbox>
          </div>
          <el-select v-model="routing[type.id].models" class="route-select" multiple filterable collapse-tags-tooltip
            :placeholder="type.id === 'image' ? '选择支持图片的模型' : '选择主用和备用模型'"
            :aria-label="'配置' + type.label + '模型'">
            <el-option v-for="model in routeOptions(type.id)" :key="model.id" :value="model.id"
              :label="model.name + ' · ' + (model.provider_name || '未关联供应商')"
              :disabled="!isReady(model)">
              <span class="route-option"><strong>{{ model.name }}</strong><small>{{ model.provider_name || '未关联供应商' }}</small><em v-if="!isReady(model)">{{ model.status.label }}</em></span>
            </el-option>
          </el-select>
          <p v-if="!routeOptions(type.id).length" class="route-empty">暂无符合条件的可用模型，请先添加或完善模型。</p>
        </article>
      </div>
    </section>

    <el-drawer v-model="editorOpen" title="编辑模型" size="min(100vw, 560px)"
      :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
      <el-alert v-if="editorError" :title="editorError" type="error" :closable="false" class="model-error" />
      <el-form id="model-form" :model="form" label-position="top" :disabled="saving" @submit.prevent="saveModel">
        <div class="field-grid">
          <el-form-item label="所属供应商" class="field-wide" required>
            <el-select v-model="form.provider_id" filterable>
              <el-option v-for="provider in providerList" :key="provider.id" :label="provider.name" :value="provider.id" />
            </el-select>
            <p v-if="formProtocol" class="hint">{{ protocols[formProtocol] }}</p>
          </el-form-item>
          <el-form-item label="显示名称" class="field-wide" required><el-input v-model="form.name" placeholder="例如 DeepSeek Flash" /></el-form-item>
          <el-form-item label="模型标识" class="field-wide" required>
            <el-input v-model="form.model_name" placeholder="供应商给出的模型 ID" />
          </el-form-item>
          <el-form-item label="输出上限（可选）">
            <el-input-number v-model="form.max_tokens" :min="1" :precision="0" controls-position="right"
              :placeholder="formProtocol === 'anthropic_messages' ? '自动设置' : '上游默认'" />
          </el-form-item>
        </div>
        <fieldset class="model-switches">
          <legend>能力与状态</legend>
          <el-checkbox v-model="form.enabled">启用模型</el-checkbox>
          <el-checkbox v-model="form.is_multimodal">支持图片输入</el-checkbox>
          <el-checkbox v-model="form.supports_reasoning">支持思考</el-checkbox>
        </fieldset>
        <Transition name="reveal">
          <div v-if="form.supports_reasoning" class="reveal-content">
            <div>
              <el-form-item v-if="nativeProtocol" label="思考强度（可选）" class="reasoning-fields">
                <el-input v-model="form.reasoning_param_value" placeholder="留空使用模型默认值" />
                <p class="hint">{{ nativeProtocol }}</p>
              </el-form-item>
              <div v-else class="field-grid reasoning-fields">
                <el-form-item label="思考参数名"><el-input v-model="form.reasoning_param_name" placeholder="reasoning_effort" /></el-form-item>
                <el-form-item label="思考参数值"><el-input v-model="form.reasoning_param_value" placeholder="medium" /></el-form-item>
                <p class="hint field-wide">官方 DeepSeek 和 Responses API 使用对应的思考参数。兼容网关可以按其文档填写参数名和值。</p>
              </div>
            </div>
          </div>
        </Transition>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="editorOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" native-type="submit" form="model-form">保存模型</el-button>
      </template>
    </el-drawer>

    <el-dialog v-model="testOpen" :title="'测试 ' + (testModel?.name || '')" width="560px">
      <el-form label-position="top" @submit.prevent="runTest">
        <el-form-item label="测试提示词"><el-input v-model="testPrompt" type="textarea" :rows="3" /></el-form-item>
        <el-form-item v-if="testModel?.is_multimodal" label="测试图片（可选）">
          <input type="file" accept="image/png,image/jpeg,image/gif,image/webp" :key="testInstance" @change="selectImage" />
        </el-form-item>
        <el-checkbox v-if="testModel?.supports_reasoning" v-model="testReasoning">启用思考</el-checkbox>
      </el-form>
      <el-alert v-if="testError" :title="testError" type="error" :closable="false" class="test-result" />
      <div v-if="testResult" class="test-result result-box">
        <strong>调用成功 · {{ testResult.latency }} 秒 · {{ testResult.tokens.total == null ? '未提供总 Token' : testResult.tokens.total + ' tokens' }}</strong>
        <p>{{ testResult.response }}</p>
      </div>
      <template #footer>
        <el-button @click="testOpen = false">关闭</el-button>
        <el-button type="primary" :loading="testing" @click="runTest">运行测试</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Cpu, Delete, Picture, Plus, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api, { errorMessage } from '../utils/axios'
import { protocols } from '../utils/providers'

const route = useRoute()
const router = useRouter()
const tab = computed(() => route.query.tab === 'routing' ? 'routing' : 'models')
const nativeProtocols = {
  anthropic_messages: '可填 low、medium 或 high。支持手动预算的模型也可填写 token 数。',
  gemini_generate_content: '可填模型支持的思考等级。Gemini 2.5 也可填写 token 预算。',
}
const types = [
  { id: 'single', label: '单选题' }, { id: 'multiple', label: '多选题' },
  { id: 'judgement', label: '判断题' }, { id: 'completion', label: '填空题' }, { id: 'image', label: '图片题' },
]
const models = ref({})
const providers = ref({})
const providerList = computed(() => Object.entries(providers.value).map(([id, provider]) => ({ id, ...provider })))
const providerFilter = computed({
  get: () => typeof route.query.provider === 'string' ? route.query.provider : 'all',
  set: value => router.replace({ query: { ...route.query, provider: value === 'all' ? undefined : value } }),
})
const modelsPage = tab => ({ path: '/models', query: { ...route.query, tab } })
const addModelsPage = computed(() => {
  const id = providers.value[providerFilter.value] ? providerFilter.value
    : providerList.value.length === 1 ? providerList.value[0].id : undefined
  return { path: '/providers', query: { provider: id, action: id ? 'models' : undefined, setup: route.query.setup } }
})
const routing = reactive(Object.fromEntries(types.map(type => [type.id, { models: [], enable_reasoning: false }])))
const search = ref('')
const filter = ref('all')
const loading = ref(true)
const savingRoute = ref(false)
const error = ref('')
const modelList = computed(() => Object.entries(models.value)
  .map(([id, model]) => ({ id, ...model, status: modelStatus(model) }))
  .sort((a, b) => Number(b.is_builtin || false) - Number(a.is_builtin || false) || a.name.localeCompare(b.name)))
const isReady = model => !!model?.available
const canTest = model => model.provider_enabled && model.base_url && (!model.auth_required || model.api_key_configured)
function modelStatus(model) {
  if (!model?.enabled) return { label: '已停用' }
  if (!model.provider_name) return { label: '缺少供应商', tone: 'status-warning' }
  if (!model.provider_enabled) return { label: '供应商已停用' }
  if (!model.base_url) return { label: '缺少地址', tone: 'status-warning' }
  if (!model.available) return { label: '缺少密钥', tone: 'status-warning' }
  return { label: '可用', tone: 'status-success' }
}
const filteredModels = computed(() => {
  const input = search.value.trim().toLowerCase()
  return modelList.value.filter(model => {
    const matches = !input || [model.name, model.model_name, model.id].some(value => value.toLowerCase().includes(input))
    const matchesProvider = providerFilter.value === 'all' || model.provider_id === providerFilter.value
    const matchesStatus = filter.value === 'all' || isReady(model) === (filter.value === 'ready')
    return matches && matchesProvider && matchesStatus
  })
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [{ data }, { data: providerData }] = await Promise.all([api.get('/api/models'), api.get('/api/providers')])
    models.value = data.models
    providers.value = providerData.providers
    for (const type of types) {
      const mapping = data.question_type_models[type.id]
      if (mapping) routing[type.id] = { models: [...mapping.models], enable_reasoning: mapping.enable_reasoning }
    }
  } catch (failure) {
    error.value = errorMessage(failure)
  } finally {
    loading.value = false
  }
}

function routeOptions(typeId) {
  const selected = new Set(routing[typeId]?.models || [])
  return modelList.value.filter(model =>
    (typeId !== 'image' || model.is_multimodal) && (isReady(model) || selected.has(model.id)))
}

function autoConfigureRoutes() {
  const textModel = modelList.value.find(model => isReady(model))
  const imageModel = modelList.value.find(model => isReady(model) && model.is_multimodal)
  let filled = 0
  for (const type of types) {
    if (routing[type.id].models.length) continue
    const candidate = type.id === 'image' ? imageModel : textModel
    if (candidate) {
      routing[type.id].models = [candidate.id]
      filled += 1
    }
  }
  if (filled) ElMessage.success(`已为 ${filled} 个题型填入模型，请检查后保存`)
  else ElMessage.warning('未找到可用模型，或所有题型都已配置')
}

async function saveAllRoutes() {
  error.value = ''
  savingRoute.value = true
  try {
    await api.put('/api/models/question-types', {
      mappings: Object.fromEntries(types.map(type => [type.id, {
        model_ids: [...routing[type.id].models],
        enable_reasoning: routing[type.id].enable_reasoning,
      }])),
    })
    ElMessage.success('全部题型路由已保存')
  } catch (failure) {
    error.value = errorMessage(failure)
  } finally {
    savingRoute.value = false
  }
}

const newForm = () => ({
  name: '', model_name: '', provider_id: '',
  max_tokens: null, enabled: true, is_multimodal: false, supports_reasoning: false,
  reasoning_param_name: 'reasoning_effort', reasoning_param_value: 'medium',
})
const form = ref(newForm())
const formProtocol = computed(() => providers.value[form.value.provider_id]?.api_protocol)
const nativeProtocol = computed(() => nativeProtocols[formProtocol.value])
const editorOpen = ref(false)
const editingId = ref('')
const saving = ref(false)
const editorError = ref('')

function editModel(model) {
  editingId.value = model.id
  editorError.value = ''
  form.value = newForm()
  for (const key of Object.keys(form.value)) {
    if (model[key] != null) form.value[key] = model[key]
  }
  if (typeof form.value.reasoning_param_value !== 'string') {
    form.value.reasoning_param_value = JSON.stringify(form.value.reasoning_param_value)
  }
  editorOpen.value = true
}

async function saveModel() {
  if (saving.value) return
  editorError.value = ''
  const payload = { ...form.value, max_tokens: form.value.max_tokens ?? null }
  payload.name = payload.name.trim()
  payload.model_name = payload.model_name.trim()
  if (!payload.name || !payload.model_name || !payload.provider_id) {
    editorError.value = '请填写名称和模型标识，并选择供应商'
    return
  }
  const reasoning = payload.reasoning_param_value.trim()
  try {
    payload.reasoning_param_value = nativeProtocol.value ? reasoning
      : reasoning.startsWith('{') ? JSON.parse(reasoning) : reasoning || 'medium'
  } catch {
    editorError.value = '思考参数值包含无效的 JSON'
    return
  }
  saving.value = true
  try {
    await api.put('/api/models/' + encodeURIComponent(editingId.value), payload)
    editorOpen.value = false
    ElMessage.success('模型配置已保存')
    await load()
  } catch (failure) {
    editorError.value = errorMessage(failure)
  } finally {
    saving.value = false
  }
}

async function removeModel(model) {
  try {
    await ElMessageBox.confirm('此模型会从所有题型路由中移除。', '删除 ' + model.name, {
      type: 'warning', cancelButtonText: '取消', confirmButtonText: '删除',
    })
  } catch { return }
  try {
    await api.delete('/api/models/' + encodeURIComponent(model.id))
    ElMessage.success('模型已删除')
    await load()
  } catch (failure) {
    error.value = errorMessage(failure)
  }
}

const testOpen = ref(false)
const testModel = ref(null)
const testPrompt = ref('')
const testImage = ref(null)
const testError = ref('')
const testResult = ref(null)
const testReasoning = ref(false)
const testing = ref(false)
const testInstance = ref(0)
function openTest(model) {
  testModel.value = model
  testPrompt.value = '请用一句话介绍你自己。'
  testImage.value = null
  testError.value = ''
  testResult.value = null
  testReasoning.value = false
  testInstance.value += 1
  testOpen.value = true
}

function selectImage(event) {
  const [file] = event.target.files
  testError.value = ''
  testImage.value = null
  if (!file) return
  if (file.size > 8 * 1024 * 1024) {
    event.target.value = ''
    testError.value = '测试图片大小不能超过 8 MiB'
    return
  }
  testImage.value = file
  if (testPrompt.value === '请用一句话介绍你自己。') testPrompt.value = '请简要描述这张图片。'
}

function readImage(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.onerror = reject
    reader.readAsDataURL(file)
  })
}

async function runTest() {
  if (testing.value) return
  const instance = testInstance.value
  const modelId = testModel.value.id
  testError.value = ''
  testResult.value = null
  testing.value = true
  try {
    const payload = { test_prompt: testPrompt.value, enable_reasoning: testReasoning.value }
    if (testImage.value) payload.image = await readImage(testImage.value)
    const { data } = await api.post('/api/models/test/' + encodeURIComponent(modelId), payload)
    if (testInstance.value === instance) testResult.value = data
  } catch (failure) {
    if (testInstance.value === instance) testError.value = errorMessage(failure, '测试失败，请检查图片或连接')
  } finally {
    testing.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.model-tabs { display: flex; flex-wrap: wrap; gap: 8px; }
.model-tabs { margin-bottom: 13px; }
.model-tabs a { display: inline-flex; align-items: center; gap: 7px; background: transparent; border: 1px solid transparent; padding: 8px 11px; border-radius: var(--radius-control); color: var(--muted); cursor: pointer; }
.model-tabs a.active { background: var(--wash); color: var(--accent); font-weight: 700; }
.model-tabs a span { font: 11px var(--mono); }
.model-panel { padding: 0; overflow: hidden; }
.model-toolbar { display: grid; grid-template-columns: minmax(0, 300px) minmax(120px, 175px) 125px; gap: 12px; padding: 16px; }
.model-row { display: grid; grid-template-columns: auto minmax(140px, 1.5fr) minmax(130px, 1fr) 88px auto; align-items: center; gap: 13px; padding: 15px 17px; border-top: 1px solid var(--line); }
.model-icon { display: grid; place-items: center; width: 39px; height: 39px; border-radius: var(--radius-panel); font-size: 19px; background: var(--wash); color: var(--accent); }
.model-identity { min-width: 0; overflow-wrap: anywhere; }
.model-title { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; }
.model-title h2 { font-size: 15px; }
.model-identity code { font-size: 12px; color: var(--muted); }
.model-provider { display: block; color: var(--muted); font-size: 12px; }
.model-capabilities, .model-actions { display: flex; flex-wrap: wrap; gap: 7px; align-items: center; }
.model-actions { gap: 12px; }
.model-label { display: inline-block; white-space: nowrap; padding: 2px 6px; border-radius: 5px; background: var(--canvas); color: var(--muted); font-size: 11px; }
.model-status { display: inline-flex; align-items: center; gap: 6px; color: var(--status-color, var(--muted)); font-size: 12px; white-space: nowrap; }
.model-status i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.model-actions .text-button:disabled { opacity: .42; cursor: default; text-decoration: none; }
.remove { height: 29px; width: 29px; }
.model-error { margin-bottom: 12px; }
.model-switches { border: 1px solid var(--line); border-radius: var(--radius-panel); }
.model-switches legend { color: var(--muted); }
.reasoning-fields { margin-top: 13px; }
.routing-head { align-items: start; }
.routing-head > div:first-child { min-width: min(100%, 360px); }
.routing-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.routing-actions .el-button + .el-button { margin-left: 0; }
.routing-note { margin: -5px 0 16px; color: var(--muted); font-size: 13px; }
.routing-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.routing-card { min-width: 0; padding: 14px; border: 1px solid var(--line); border-radius: var(--radius-control); background: var(--canvas); }
.routing-card-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; }
.routing-card-head h3 { margin: 0; font-size: 15px; }
.routing-card-head span { color: var(--muted); font-size: 12px; }
.route-select { width: 100%; }
.route-option { display: flex; align-items: center; gap: 9px; min-width: 0; }
.route-option strong { overflow: hidden; text-overflow: ellipsis; }
.route-option small { margin-left: auto; color: var(--muted); }
.route-option em { color: var(--status-warning-ink); font-size: 11px; font-style: normal; }
.route-empty { margin: 8px 0 0; color: var(--muted); font-size: 12px; }
.test-result { margin-top: 15px; }
.result-box { background: var(--wash); color: var(--ink); padding: 12px; border-radius: var(--radius-control); }
.result-box p { margin: 8px 0 0; white-space: pre-wrap; overflow-wrap: anywhere; }
@media (max-width: 1020px) { .model-row { grid-template-columns: auto minmax(125px, 1fr) 82px auto; } .model-capabilities { grid-column: 2; grid-row: 2; } }
@media (max-width: 520px) {
  .model-row { grid-template-columns: auto minmax(0, 1fr) auto; gap: 6px 9px; }
  .model-status { grid-column: 3; grid-row: 1; justify-self: end; }
  .model-actions { grid-column: 2 / -1; grid-row: 3; }
  .model-toolbar { grid-template-columns: minmax(0, 1fr) 104px; padding: 11px; gap: 7px; }
  .model-toolbar .el-input { grid-column: 1 / -1; }
  .routing-grid { grid-template-columns: minmax(0, 1fr); }
  .routing-head { align-items: stretch; }
  .routing-actions { width: 100%; }
  .routing-actions .el-button { flex: 1; }
}
</style>
