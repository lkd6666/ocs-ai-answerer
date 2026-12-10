<template>
  <div>
    <div class="page-intro">
      <div><h1>配置引导</h1><p>连接模型供应商，设置答题路由，再把题库配置导入 OCS。</p></div>
      <el-button plain :icon="Refresh" :loading="loading" @click="load">刷新进度</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="setup-error" />
    <section class="panel setup-panel" v-loading="loading">
      <div class="panel-head">
        <h2>{{ complete ? '题库服务已就绪' : '接入步骤' }}</h2>
        <span v-if="health" class="setup-count">{{ completedCount }} / {{ steps.length }} 项就绪</span>
      </div>
      <ol>
        <li v-for="(step, index) in steps" :key="step.title" :class="{ current: health && index === next }">
          <span :class="['setup-number', { done: step.done }]" :aria-label="step.done ? '已就绪' : undefined">
            <el-icon v-if="step.done"><Check /></el-icon>
            <template v-else>{{ index + 1 }}</template>
          </span>
          <div><h3>{{ step.title }}</h3><p>{{ step.detail }}</p></div>
          <el-button tag="router-link" :to="{ path: step.path, query: { ...step.query, setup: '1' } }"
            :type="health && index === next ? 'primary' : 'default'">{{ step.action }}</el-button>
        </li>
      </ol>
      <p v-if="complete" class="hint">在 OCS 发起一次搜题后，可到「答题记录」查看调用结果。</p>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import api, { errorMessage } from '../utils/axios'
import { setupSteps } from '../utils/setup'

const health = ref(null)
const answerConfigured = ref(false)
const loading = ref(true)
const error = ref('')
const steps = computed(() => setupSteps(health.value, answerConfigured.value))
const completedCount = computed(() => steps.value.filter(step => step.done).length)
const next = computed(() => steps.value.findIndex(step => !step.done))
const complete = computed(() => next.value === -1)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [{ data: summary }, { data: auth }] = await Promise.all([api.get('/api/health'), api.get('/api/auth/status')])
    health.value = summary
    answerConfigured.value = auth.answer_configured
  } catch (failure) {
    error.value = errorMessage(failure, '无法获取配置进度')
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.setup-panel { max-width: 860px; }
.setup-error { margin-bottom: 14px; }
.setup-count { color: var(--muted); font: 12px var(--mono); }
.setup-panel ol { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.setup-panel li { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 12px; align-items: center; padding: 13px; border: 1px solid var(--line); border-radius: var(--radius-control); transition: background var(--motion-panel) ease; }
.setup-panel li.current { background: var(--wash); }
.setup-panel h3 { margin: 0; font-size: 15px; }
.setup-panel li p { margin: 3px 0 0; color: var(--muted); font-size: 13px; }
.setup-number { display: grid; place-items: center; width: 31px; height: 31px; border-radius: var(--radius-control); background: var(--canvas); color: var(--muted); font: 13px var(--mono); }
.current .setup-number { color: var(--accent); }
.setup-number.done { color: var(--status-success-ink); background: var(--status-success-bg); }
@media (max-width: 520px) {
  .setup-panel li { grid-template-columns: auto minmax(0, 1fr); align-items: start; }
  .setup-panel li .el-button { grid-column: 2; justify-self: start; }
}
</style>
