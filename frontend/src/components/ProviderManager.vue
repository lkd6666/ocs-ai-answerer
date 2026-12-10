<template>
  <div>
    <div class="page-intro">
      <div><h1>供应商管理</h1><p>每个供应商保存一套连接设置，旗下模型共享 API 地址、协议和密钥。</p></div>
      <el-button type="primary" :icon="Plus" @click="edit()">添加供应商</el-button>
    </div>
    <el-alert v-if="error" class="provider-error" :title="error" type="error" :closable="false" />

    <section class="panel providers-panel" v-loading="loading">
      <div v-if="providerList.length" class="provider-list">
        <article v-for="provider in providerList" :key="provider.id" class="provider-row">
          <span class="provider-icon"><el-icon><Connection /></el-icon></span>
          <div class="provider-identity">
            <h2>{{ provider.name }}</h2>
            <code>{{ provider.base_url || '未填写 API 地址' }}</code>
            <div class="provider-meta">
              <span>{{ protocols[provider.api_protocol] || provider.api_protocol }}</span>
              <span :class="provider.status.tone">{{ provider.status.label }}</span>
            </div>
          </div>
          <div class="provider-actions">
            <RouterLink :to="modelPage(provider)">{{ provider.model_count }} 个模型 <el-icon><ArrowRight /></el-icon></RouterLink>
            <el-button @click="edit(provider)">编辑</el-button>
            <el-button type="primary" plain :icon="Plus" @click="importing = provider">添加模型</el-button>
            <el-button v-if="!provider.model_count" :icon="Delete" aria-label="删除供应商" @click="remove(provider)" />
          </div>
        </article>
      </div>
      <el-empty v-else-if="!loading && !error" description="添加供应商后，可以一次导入多个模型。" :image-size="85" />
    </section>

    <el-drawer v-model="editing" :title="editingProvider ? '编辑供应商' : '添加供应商'" size="min(100vw, 540px)"
      :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
      <el-alert v-if="editorError" :title="editorError" type="error" :closable="false" class="provider-error" />
      <el-form id="provider-form" label-position="top" :disabled="saving" @submit.prevent="save">
        <el-form-item v-if="!editingProvider" label="供应商模板">
          <el-select v-model="presetId" @change="applyPreset">
            <el-option label="自定义供应商" value="custom" />
            <el-option v-for="preset in providerPresets" :key="preset.id" :label="preset.name" :value="preset.id" />
          </el-select>
          <a v-if="selectedPreset" class="provider-docs" :href="selectedPreset.docs" target="_blank" rel="noreferrer">查看供应商文档 ↗</a>
        </el-form-item>
        <el-form-item label="供应商名称" required>
          <el-input v-model="draft.name" placeholder="例如 阿里云百炼 · 北京" />
        </el-form-item>
        <el-form-item label="接口协议" required>
          <el-select v-model="draft.api_protocol">
            <el-option v-for="(label, id) in protocols" :key="id" :label="label" :value="id" />
          </el-select>
        </el-form-item>
        <el-form-item label="API 基础地址" required>
          <el-input v-model="draft.base_url" placeholder="https://api.example.com/v1" />
        </el-form-item>
        <el-checkbox v-model="draft.auth_required">使用 API 密钥</el-checkbox>
        <Transition name="reveal">
          <div v-if="draft.auth_required" class="reveal-content">
            <div>
              <el-form-item label="API 密钥" class="provider-key">
                <el-input v-model="draft.api_key" type="password" show-password autocomplete="new-password"
                  :placeholder="editingProvider?.api_key_configured ? '已保存，留空时保留' : '输入供应商提供的密钥'"
                  :disabled="draft.clear_key" />
                <el-checkbox v-if="editingProvider?.api_key_configured" v-model="draft.clear_key">清除已保存的密钥</el-checkbox>
              </el-form-item>
            </div>
          </div>
        </Transition>
        <p v-if="!draft.auth_required && editingProvider?.api_key_configured" class="hint">保存后会清除原密钥。</p>
        <div><el-checkbox v-model="draft.enabled">启用供应商</el-checkbox></div>
        <p v-if="editingProvider?.model_count" class="hint">连接设置与启停状态会应用到此供应商下的 {{ editingProvider.model_count }} 个模型。停用期间保留题型路由。</p>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="editing = false">取消</el-button>
        <el-button type="primary" :loading="saving" native-type="submit" form="provider-form">
          {{ editingProvider ? '保存供应商' : '保存并添加模型' }}
        </el-button>
      </template>
    </el-drawer>

    <ProviderModelImport v-if="importing" :provider="importing" @closed="importing = null" @imported="load" />
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Plus } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import ProviderModelImport from './ProviderModelImport.vue'
import api, { errorMessage } from '../utils/axios'
import { protocols, providerPresets } from '../utils/providers'

const route = useRoute()
const router = useRouter()
const providers = ref({})
const providerList = computed(() => Object.entries(providers.value)
  .map(([id, config]) => ({ ...config, id, status: providerStatus(config) })))
const loading = ref(true)
const error = ref('')
const editing = ref(false)
const editingProvider = ref(null)
const importing = ref(null)
const saving = ref(false)
const editorError = ref('')
const presetId = ref('custom')
const selectedPreset = computed(() => providerPresets.find(preset => preset.id === presetId.value))
const draft = ref({})
const modelPage = provider => ({ path: '/models', query: { provider: provider.id, setup: route.query.setup } })

function providerStatus(provider) {
  if (!provider.enabled) return { label: '已停用' }
  if (!provider.base_url) return { label: '缺少地址', tone: 'status-warning' }
  if (!provider.auth_required) return { label: '无需密钥', tone: 'status-success' }
  if (!provider.api_key_configured) return { label: '缺少密钥', tone: 'status-warning' }
  return { label: '已保存密钥', tone: 'status-success' }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const { data } = await api.get('/api/providers')
    providers.value = data.providers
  } catch (failure) {
    error.value = errorMessage(failure, '无法读取供应商列表')
  } finally {
    loading.value = false
  }
}

function edit(provider = null) {
  editingProvider.value = provider
  presetId.value = 'custom'
  editorError.value = ''
  draft.value = {
    name: provider?.name ?? '', base_url: provider?.base_url ?? '',
    api_protocol: provider?.api_protocol ?? 'chat_completions', api_key: '',
    auth_required: provider?.auth_required ?? true, enabled: provider?.enabled ?? true, clear_key: false,
  }
  editing.value = true
}

function applyPreset() {
  const preset = selectedPreset.value
  draft.value.name = preset?.name ?? ''
  draft.value.base_url = preset?.base_url ?? ''
  draft.value.api_protocol = preset?.api_protocol ?? 'chat_completions'
  draft.value.api_key = ''
}

async function save() {
  if (saving.value) return
  const { name, base_url, api_protocol, auth_required, enabled, api_key, clear_key } = draft.value
  const payload = { name: name.trim(), base_url: base_url.trim(), api_protocol, auth_required, enabled }
  if (!payload.name || !payload.base_url) {
    editorError.value = '请填写供应商名称和 API 基础地址'
    return
  }
  if (auth_required && (clear_key || api_key.trim())) payload.api_key = clear_key ? '' : api_key.trim()
  editorError.value = ''
  saving.value = true
  try {
    const current = editingProvider.value
    if (current) {
      await api.put('/api/providers/' + current.id, payload)
    } else {
      const { data } = await api.post('/api/providers', payload)
      importing.value = { id: data.provider_id, ...data.provider }
    }
    editing.value = false
    draft.value.api_key = ''
    ElMessage.success('供应商已保存')
    await load()
  } catch (failure) {
    editorError.value = errorMessage(failure)
  } finally {
    saving.value = false
  }
}

async function remove(provider) {
  try {
    await ElMessageBox.confirm('删除后如需再次使用，需要重新填写连接配置。', '删除 ' + provider.name, {
      type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消',
    })
  } catch { return }
  try {
    await api.delete('/api/providers/' + provider.id)
    ElMessage.success('供应商已删除')
    await load()
  } catch (failure) {
    error.value = errorMessage(failure)
  }
}

onMounted(async () => {
  await load()
  const providerId = route.query.provider
  if (route.path === '/providers' && route.query.action === 'models' && typeof providerId === 'string' && providers.value[providerId]) {
    importing.value = { id: providerId, ...providers.value[providerId] }
    await router.replace({ query: { setup: route.query.setup } })
  }
})
</script>

<style scoped>
.providers-panel { padding: 0; overflow: hidden; }
.provider-error { margin-bottom: 14px; }
.provider-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 14px; align-items: center; padding: 18px; }
.provider-row + .provider-row { border-top: 1px solid var(--line); }
.provider-icon { display: grid; place-items: center; width: 40px; height: 40px; border-radius: var(--radius-control); background: var(--wash); color: var(--accent); font-size: 19px; }
.provider-identity h2 { font-size: 16px; overflow-wrap: anywhere; }
.provider-identity code { color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
.provider-meta, .provider-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.provider-meta { color: var(--muted); font-size: 12px; margin-top: 4px; }
.provider-meta span + span { color: var(--status-color, var(--muted)); padding-inline-start: 8px; border-inline-start: 1px solid var(--line); }
.provider-actions a { display: inline-flex; align-items: center; gap: 3px; font-size: 13px; margin-right: 7px; }
.provider-actions .el-button + .el-button { margin-left: 0; }
.provider-docs { font-size: 12px; }
.provider-key { margin-top: 10px; margin-bottom: 3px; }
@media (max-width: 1050px) {
  .provider-row { grid-template-columns: auto minmax(0, 1fr); row-gap: 8px; }
  .provider-actions { grid-column: 2; }
}
</style>
