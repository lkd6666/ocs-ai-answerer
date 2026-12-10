<template>
  <el-drawer v-model="open" title="添加模型" size="min(100vw, 620px)" @closed="$emit('closed')"
    :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
    <div class="import-heading"><strong>{{ provider.name }}</strong><span>{{ protocols[provider.api_protocol] }}</span></div>
    <div class="import-tabs" aria-label="添加方式">
      <button v-for="tab in tabs" :key="tab.id" type="button" :class="{ active: mode === tab.id }"
        :aria-pressed="mode === tab.id" :disabled="saving" @click="changeMode(tab.id)">{{ tab.label }}</button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="import-alert" />

    <Transition name="workspace-page" mode="out-in">
      <div v-if="mode === 'catalog'" key="catalog">
        <div class="catalog-toolbar">
          <el-input v-model="search" :prefix-icon="Search" clearable aria-label="搜索供应商模型" placeholder="搜索名称或模型标识" />
          <el-button :icon="Refresh" :loading="loading" :disabled="!catalogReady || saving" @click="loadCatalog">拉取模型</el-button>
        </div>
        <el-alert v-if="catalogError" :title="catalogError" type="warning" :closable="false" class="import-alert" />
        <p v-if="!catalogReady" class="hint">{{ catalogUnavailable }}</p>
        <template v-if="catalog.length">
          <div class="catalog-summary">
            <el-checkbox v-model="allVisibleSelected" :indeterminate="someVisibleSelected"
              :disabled="!visibleAvailable.length || saving">选择筛选结果</el-checkbox>
            <span>已选 {{ selected.size }} 个 · 共 {{ visibleCatalog.length }} 个结果</span>
          </div>
          <ul v-if="visibleCatalog.length" class="catalog-list" aria-label="供应商模型列表">
            <li v-for="entry in visibleCatalog" :key="entry.id">
              <el-checkbox :model-value="selected.has(entry.id)" :disabled="saving || existing.has(entry.id)"
                @change="checked => select(entry.id, checked)">
                <span class="catalog-entry">
                  <strong>{{ entry.name }}</strong>
                  <code v-if="entry.name !== entry.id">{{ entry.id }}</code>
                </span>
              </el-checkbox>
              <span v-if="existing.has(entry.id)" class="hint">已添加</span>
            </li>
          </ul>
          <p v-else class="hint">没有匹配的模型。</p>
        </template>
        <p v-else-if="catalogLoaded && !loading && !catalogError" class="hint">供应商未返回模型，可切换到手动输入。</p>
      </div>
      <div v-else key="manual">
        <label for="manual-model-ids">模型标识</label>
        <el-input id="manual-model-ids" v-model="manual" type="textarea" :rows="7" :disabled="saving"
          placeholder="每行一个模型标识" class="manual-input" />
        <p class="hint">使用供应商文档中的模型 ID。火山方舟也可填写推理接入点 ID。</p>
      </div>
    </Transition>

    <div class="import-options">
      <el-checkbox v-model="multimodal" :disabled="saving">支持图片输入</el-checkbox>
      <el-checkbox v-model="reasoning" :disabled="saving">支持思考</el-checkbox>
      <p class="hint">这些选项应用到本批模型，也可以在模型管理中逐个设置。</p>
    </div>
    <template #footer>
      <el-button :disabled="saving" @click="open = false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!pending.length" @click="add">
        {{ pending.length ? '添加 ' + pending.length + ' 个模型' : '添加模型' }}
      </el-button>
    </template>
  </el-drawer>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import api, { errorMessage } from '../utils/axios'
import { protocols } from '../utils/providers'

const props = defineProps({ provider: { type: Object, required: true } })
const emit = defineEmits(['closed', 'imported'])
const path = '/api/providers/' + props.provider.id
const open = ref(true)
const mode = ref('catalog')
const tabs = [{ id: 'catalog', label: '从供应商选择' }, { id: 'manual', label: '手动输入' }]
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const catalogError = ref('')
const catalogLoaded = ref(false)
const catalog = ref([])
const selected = ref(new Set())
const existing = ref(new Set())
const search = ref('')
const manual = ref('')
const multimodal = ref(false)
const reasoning = ref(false)
const abort = new AbortController()

const catalogUnavailable = computed(() => {
  const provider = props.provider
  if (!provider.enabled) return '供应商已停用，可手动添加模型，启用后再拉取目录。'
  if (!provider.base_url) return '请先在供应商设置中填写地址，或手动添加模型。'
  if (provider.auth_required && !provider.api_key_configured) return '请先保存 API 密钥，或手动添加模型。'
  return ''
})
const catalogReady = computed(() => !catalogUnavailable.value)
const visibleCatalog = computed(() => {
  const query = search.value.trim().toLowerCase()
  return catalog.value.filter(entry => entry.id.toLowerCase().includes(query) || entry.name.toLowerCase().includes(query))
})
const visibleAvailable = computed(() => visibleCatalog.value.filter(entry => !existing.value.has(entry.id)))
const selectedVisible = computed(() => visibleAvailable.value.filter(entry => selected.value.has(entry.id)).length)
const allVisibleSelected = computed({
  get: () => !!visibleAvailable.value.length && selectedVisible.value === visibleAvailable.value.length,
  set: checked => {
    for (const entry of visibleAvailable.value) select(entry.id, checked)
  },
})
const someVisibleSelected = computed(() => !!selectedVisible.value && !allVisibleSelected.value)
const normalizeId = id => props.provider.api_protocol === 'gemini_generate_content' ? id.replace(/^models\//, '') : id
const pending = computed(() => {
  if (mode.value === 'catalog') {
    return catalog.value.filter(entry => selected.value.has(entry.id) && !existing.value.has(entry.id))
  }
  const ids = manual.value.split(/\r?\n/).map(value => normalizeId(value.trim())).filter(Boolean)
  return [...new Set(ids)].filter(id => !existing.value.has(id)).map(id => ({ id, name: id }))
})

function select(id, checked) {
  if (checked) selected.value.add(id)
  else selected.value.delete(id)
}

function changeMode(next) {
  mode.value = next
  error.value = ''
}

async function loadCatalog() {
  if (!catalogReady.value || loading.value) return
  loading.value = true
  catalogError.value = ''
  try {
    const { data } = await api.get(path + '/catalog', { signal: abort.signal })
    catalog.value = data.models
    selected.value = new Set(data.models.filter(entry => selected.value.has(entry.id)).map(entry => entry.id))
    catalogLoaded.value = true
  } catch (failure) {
    if (!abort.signal.aborted) catalogError.value = errorMessage(failure) + '，可切换到手动输入。'
  } finally {
    loading.value = false
  }
}

async function loadExistingModels() {
  try {
    const { data } = await api.get('/api/models', { signal: abort.signal })
    existing.value = new Set(Object.values(data.models)
      .filter(model => model.provider_id === props.provider.id).map(model => normalizeId(model.model_name)))
  } catch (failure) {
    if (!abort.signal.aborted) error.value = errorMessage(failure, '无法读取已添加的模型')
  }
}

async function add() {
  if (saving.value || !pending.value.length) return
  saving.value = true
  error.value = ''
  const models = pending.value.map(entry => ({
    name: entry.name, model_name: entry.id, is_multimodal: multimodal.value, supports_reasoning: reasoning.value,
  }))
  try {
    const { data } = await api.post(path + '/models', { models })
    const skipped = data.skipped.length
    ElMessage.success('已添加 ' + data.model_ids.length + ' 个模型' + (skipped ? '，跳过 ' + skipped + ' 个已有模型' : ''))
    open.value = false
    emit('imported')
  } catch (failure) {
    error.value = errorMessage(failure, '无法添加模型')
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  loadExistingModels()
  loadCatalog()
})
onUnmounted(() => abort.abort())
</script>

<style scoped>
.import-heading, .import-tabs, .catalog-summary, .import-options { display: flex; flex-wrap: wrap; align-items: center; gap: 9px; }
.import-heading { margin-bottom: 15px; overflow-wrap: anywhere; }
.import-heading span, .catalog-summary > span { color: var(--muted); font-size: 12px; }
.import-tabs { margin-bottom: 14px; border-bottom: 1px solid var(--line); padding-bottom: 10px; }
.import-tabs button { border: 0; background: transparent; color: var(--muted); padding: 7px 10px; border-radius: var(--radius-control); cursor: pointer; transition: color var(--motion-fast) ease, background-color var(--motion-fast) ease; }
.import-tabs button:hover { background: var(--canvas); color: var(--accent); }
.import-tabs button.active { background: var(--wash); color: var(--accent); font-weight: 650; }
.catalog-toolbar { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
.catalog-summary { justify-content: space-between; margin-top: 8px; }
.catalog-list { list-style: none; padding: 0; margin: 0; max-height: min(45dvh, 375px); overflow: auto; border: 1px solid var(--line); border-radius: var(--radius-control); }
.catalog-list li { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 9px 12px; }
.catalog-list li + li { border-top: 1px solid var(--line); }
.catalog-list .el-checkbox { margin: 0; min-width: 0; height: auto; white-space: normal; }
.catalog-list li > span { white-space: nowrap; }
.catalog-entry { display: grid; overflow-wrap: anywhere; }
.catalog-entry code { color: var(--muted); font-size: 11px; }
.import-alert, .manual-input { margin-top: 10px; }
.import-options { margin-top: 15px; border-top: 1px solid var(--line); padding-top: 9px; }
.import-options .hint { flex-basis: 100%; margin: 0; }
</style>
