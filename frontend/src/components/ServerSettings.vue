<template>
  <div v-loading="loading">
    <div class="page-intro">
      <div><h1>服务设置</h1><p>调整网络、日志和全局思考策略。</p></div>
      <el-button type="primary" :icon="Check" :loading="saving" :disabled="!loaded" @click="save">保存设置</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="settings-error" />
    <el-alert v-if="note" :title="note" type="info" :closable="true" @close="note = ''" class="settings-error" />

    <el-form label-position="top" @submit.prevent="save">
      <div class="settings-grid">
        <section class="panel">
          <div class="panel-head"><h2>请求与日志</h2></div>
          <div class="field-grid">
            <el-form-item label="HTTP 代理" class="field-wide"><el-input v-model="form.HTTP_PROXY" placeholder="可选" /></el-form-item>
            <el-form-item label="HTTPS 代理" class="field-wide"><el-input v-model="form.HTTPS_PROXY" placeholder="可选" /></el-form-item>
            <el-form-item label="超时（秒）"><el-input v-model="form.TIMEOUT" type="number" min="1" /></el-form-item>
            <el-form-item label="重试次数"><el-input v-model="form.MAX_RETRIES" type="number" min="0" /></el-form-item>
            <el-form-item label="答题记录文件"><el-input v-model="form.CSV_LOG_FILE" /></el-form-item>
            <el-form-item label="日志级别">
              <el-select v-model="form.LOG_LEVEL"><el-option v-for="level in levels" :key="level" :label="level" :value="level" /></el-select>
            </el-form-item>
          </div>
        </section>
        <section class="panel">
          <div class="panel-head"><div><h2>思考策略</h2><p>模型需支持思考。各题型仍可在模型管理中单独启用。</p></div></div>
          <div class="switch-list">
            <el-checkbox v-model="form.ENABLE_REASONING" true-value="true" false-value="false">所有题型启用思考</el-checkbox>
            <el-checkbox v-model="form.AUTO_REASONING_FOR_MULTIPLE" true-value="true" false-value="false">多选题自动启用思考</el-checkbox>
            <el-checkbox v-model="form.AUTO_REASONING_FOR_IMAGES" true-value="true" false-value="false">图片题自动启用思考</el-checkbox>
          </div>
        </section>
        <section class="panel">
          <div class="panel-head"><div><h2>监听设置</h2><p>保存后重启服务生效。</p></div></div>
          <div class="field-grid">
            <el-form-item label="绑定地址"><el-input v-model="form.HOST" /></el-form-item>
            <el-form-item label="端口"><el-input v-model="form.PORT" type="number" min="1" max="65535" /></el-form-item>
          </div>
        </section>
      </div>
    </el-form>
    <section class="panel secret-panel">
      <div class="panel-head"><h2>管理密码</h2></div>
      <el-form label-position="top" @submit.prevent="changeAdminPassword">
        <el-form-item label="新密码" class="password-field">
          <el-input v-model="newPassword" type="password" show-password placeholder="至少 8 个字符" autocomplete="new-password" />
        </el-form-item>
        <el-button plain native-type="submit" :loading="changing" :disabled="!newPassword">更新密码</el-button>
      </el-form>
    </section>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { Check } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import api, { errorMessage } from '../utils/axios'
import { saveApiKey } from '../utils/auth'

const form = reactive({
  HTTP_PROXY: '', HTTPS_PROXY: '', TIMEOUT: '', MAX_RETRIES: '', CSV_LOG_FILE: '', LOG_LEVEL: 'INFO',
  ENABLE_REASONING: 'false', AUTO_REASONING_FOR_MULTIPLE: 'true', AUTO_REASONING_FOR_IMAGES: 'true',
  HOST: '', PORT: '',
})
const levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
const loaded = ref(false)
const loading = ref(false)
const saving = ref(false)
const changing = ref(false)
const error = ref('')
const note = ref('')
const newPassword = ref('')

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/api/config')
    for (const name of Object.keys(form)) form[name] = data[name]
    loaded.value = true
  } catch (failure) {
    error.value = errorMessage(failure)
  } finally {
    loading.value = false
  }
}

async function save() {
  if (!loaded.value || saving.value) return
  saving.value = true
  error.value = ''
  note.value = ''
  try {
    const { data } = await api.post('/api/config', form)
    if (data.restart_required) note.value = data.note
    ElMessage.success('服务设置已保存')
  } catch (failure) {
    error.value = errorMessage(failure)
  } finally {
    saving.value = false
  }
}

async function changeAdminPassword() {
  if (changing.value || !newPassword.value) return
  error.value = ''
  changing.value = true
  const password = newPassword.value
  try {
    await api.post('/api/auth/update-key', { new_key: password })
    saveApiKey(password)
    newPassword.value = ''
    ElMessage.success('管理密码已更新')
  } catch (failure) {
    error.value = errorMessage(failure)
  } finally {
    changing.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.settings-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.secret-panel { margin-top: 16px; }
.password-field { max-width: 360px; }
.switch-list { display: grid; justify-items: start; }
.settings-error { margin-bottom: 15px; }
@media (max-width: 720px) { .settings-grid { grid-template-columns: 1fr; } }
</style>
