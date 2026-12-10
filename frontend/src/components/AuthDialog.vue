<template>
  <div class="auth-layout">
    <header class="auth-header">
      <div class="auth-brand">
        <span class="brand-mark"><el-icon><Connection /></el-icon></span>
        <span><strong>OCS</strong> 题库工作台</span>
      </div>
      <button class="icon-button theme-toggle" type="button" :aria-label="themeLabel" :title="themeLabel" @click="emit('toggle-theme')">
        <el-icon><component :is="dark ? Sunny : Moon" /></el-icon>
      </button>
    </header>

    <main class="auth-main">
      <section class="auth-card" aria-labelledby="auth-title">
        <h1 id="auth-title">{{ creating ? '设置管理密码' : '登录工作台' }}</h1>

        <p v-if="status?.setup_required && !status.setup_available" class="setup-note">首次设置请在服务所在电脑打开工作台。</p>

        <el-form label-position="top" @submit.prevent="submit">
          <el-form-item label="密码">
            <el-input
              v-model="password"
              type="password"
              show-password
              autofocus
              size="large"
              :disabled="busy"
              :placeholder="creating ? '至少 8 个字符' : '输入管理密码'"
              :autocomplete="creating ? 'new-password' : 'current-password'"
              :aria-describedby="error ? 'password-error' : creating ? 'password-hint' : undefined"
              :aria-invalid="Boolean(error)"
              @input="error = ''"
            />
          </el-form-item>
          <p v-if="error" id="password-error" class="field-message field-error" role="alert">{{ error }}</p>
          <p v-else-if="creating" id="password-hint" class="field-message">支持中文、字母、数字和符号。</p>
          <el-button native-type="submit" type="primary" size="large" :loading="busy" class="auth-submit">
            {{ creating ? '保存并进入' : '登录' }}
          </el-button>
        </el-form>

        <button v-if="status?.admin_configured && status.setup_required && status.setup_available"
          class="text-button auth-mode" :disabled="busy" @click="toggleMode">
          {{ creating ? '使用已有密码' : '设置新密码' }}
        </button>
      </section>
    </main>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { Moon, Sunny } from '@element-plus/icons-vue'
import api, { errorMessage } from '../utils/axios'

const props = defineProps({ status: Object, dark: Boolean })
const emit = defineEmits(['authenticated', 'toggle-theme'])
const useExisting = ref(false)
const password = ref('')
const busy = ref(false)
const error = ref('')
const creating = computed(() => props.status?.setup_required && props.status.setup_available && !useExisting.value)
const themeLabel = computed(() => props.dark ? '切换浅色模式' : '切换深色模式')

function toggleMode() {
  useExisting.value = !useExisting.value
  password.value = ''
  error.value = ''
}

async function submit() {
  if (busy.value) return
  error.value = ''
  if (!password.value) {
    error.value = '请输入管理密码'
    return
  }
  if (creating.value && [...password.value].length < 8) {
    error.value = '请输入至少 8 个字符'
    return
  }

  busy.value = true
  try {
    if (creating.value) {
      await api.post('/api/auth/setup', { token: password.value }, { skipAuthRedirect: true })
    } else {
      await api.post('/api/auth/verify', { api_key: password.value }, { skipAuthRedirect: true })
    }
    emit('authenticated', password.value)
  } catch (failure) {
    error.value = errorMessage(failure, '无法连接题库服务，请稍后重试')
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.auth-layout {
  min-height: 100dvh;
  display: grid;
  grid-template-rows: auto 1fr;
  background: radial-gradient(ellipse 580px 450px at 50% 50%, var(--auth-glow), transparent), var(--canvas);
}
.auth-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 22px clamp(20px, 4vw, 60px);
}
.auth-brand { display: flex; gap: 11px; align-items: center; color: var(--muted); font-weight: 500; }
.auth-brand strong { color: var(--ink); font-size: 17px; margin-right: 4px; }
.auth-brand .brand-mark { width: 37px; height: 37px; font-size: 20px; }
.theme-toggle { width: 36px; height: 36px; }
.auth-main { display: grid; place-items: center; padding: 16px 20px 90px; }
.auth-card {
  width: min(100%, 420px);
  padding: clamp(24px, 5vw, 38px);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-dialog);
  box-shadow: 0 18px 54px var(--auth-shadow);
}
h1 { margin: 0 0 25px; font-size: clamp(24px, 5vw, 29px); line-height: 1.25; letter-spacing: -.04em; }
.setup-note { margin: -12px 0 16px; color: var(--muted); }
.auth-card :deep(.el-form-item) { margin-bottom: 0; }
.auth-card :deep(.el-form-item__label) { color: var(--ink); font-weight: 650; margin-bottom: 6px; }
.auth-card :deep(.el-input__wrapper) { background-color: var(--field-surface); }
.auth-card :deep(.el-input__inner) { font-size: 15px; }
.field-message { color: var(--muted); font-size: 13px; margin: 8px 0 0; }
.field-error { color: var(--error-ink); }
.auth-submit { width: 100%; margin-top: 20px; font-weight: 650; }
.auth-mode { display: block; font-size: 13px; margin: 16px auto 0; }
@media (max-width: 540px) { .auth-main { padding-bottom: 58px; } }
</style>
