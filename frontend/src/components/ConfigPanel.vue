<template>
  <div class="overview">
    <div class="page-intro">
      <div><h1>服务概览</h1><p>查看模型就绪情况和 OCS 题库接入状态。</p></div>
      <el-button plain :icon="Refresh" :loading="loading" @click="load">刷新状态</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="overview-error" />

    <section class="overview-hero">
      <div class="hero-content">
        <h2>连接模型，接入 OCS</h2>
        <p>为不同题型分配模型，生成带鉴权的题库配置，再从 OCS 脚本发起搜题。</p>
        <div class="button-row hero-actions">
          <RouterLink to="/setup" class="hero-primary">配置引导 <el-icon><ArrowRight /></el-icon></RouterLink>
          <RouterLink to="/providers" class="hero-secondary">管理供应商</RouterLink>
        </div>
      </div>
      <div class="diagram" aria-hidden="true">
        <div class="diagram-node diagram-source"><el-icon><Monitor /></el-icon><span>OCS</span></div>
        <span class="diagram-line"></span>
        <div class="diagram-node diagram-api"><el-icon><Link /></el-icon><span>题库 API</span></div>
        <span class="diagram-line"></span>
        <div class="diagram-node diagram-target"><el-icon><Grid /></el-icon><span>模型</span></div>
      </div>
    </section>

    <div class="metrics">
      <section class="panel metric">
        <div class="metric-label"><span class="metric-icon"><el-icon><Grid /></el-icon></span><h2>可用模型</h2></div>
        <div class="metric-value">{{ health?.enabled_model_count ?? '—' }}</div>
        <p>{{ health?.configured_provider_count ?? '—' }} 个供应商已就绪 · 共 {{ health?.model_count ?? '—' }} 个模型</p>
      </section>
      <section class="panel metric">
        <div class="metric-label"><span class="metric-icon"><el-icon><List /></el-icon></span><h2>就绪题型</h2></div>
        <div class="metric-value">{{ health?.ready_question_types.length ?? '—' }}<small> / 5</small></div>
        <p>{{ readyTypes || '在模型管理中配置题型路由' }}</p>
      </section>
      <section class="panel metric">
        <div class="metric-label"><span class="metric-icon"><el-icon><Picture /></el-icon></span><h2>图片输入</h2></div>
        <div class="metric-value metric-word" :class="{ 'status-success': imageReady, 'status-warning': health && !imageReady }">
          {{ !health ? '—' : imageReady ? '已就绪' : '待配置' }}
        </div>
        <p>支持 DeepSeek Flash 和其他视觉模型</p>
      </section>
    </div>

    <div class="overview-bottom">
      <section class="panel">
        <div class="panel-head"><h2>接入进度</h2><RouterLink to="/ocs">打开接入页 ↗</RouterLink></div>
        <ol class="setup-list">
          <li v-for="step in steps" :key="step.title">
            <span :class="['step-icon', { done: step.done }]">
              <el-icon v-if="step.done"><Check /></el-icon>
              <el-icon v-else><Minus /></el-icon>
            </span>
            <span><strong>{{ step.title }}</strong></span>
            <RouterLink :to="{ path: step.path, query: step.query }" class="step-link">{{ step.done ? '查看' : '配置' }} <el-icon><ArrowRight /></el-icon></RouterLink>
          </li>
        </ol>
      </section>
      <section class="panel endpoint">
        <div class="panel-head"><h2>答题接口</h2><span class="method">POST</span></div>
        <code class="inline-code">{{ answerUrl }}</code>
        <p class="hint">请求使用 <code>X-API-Key</code> 或 <code>Bearer</code> 答题令牌。</p>
        <div class="button-row"><el-button plain :icon="CopyDocument" @click="copyUrl">复制接口地址</el-button><RouterLink to="/docs">查看接口文档 ↗</RouterLink></div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { CopyDocument, Refresh } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import api, { errorMessage } from '../utils/axios'
import { copyText } from '../utils/copy'
import { setupSteps } from '../utils/setup'

const health = ref(null)
const answerConfigured = ref(false)
const loading = ref(false)
const error = ref('')
const answerUrl = new URL('/api/answer', window.location.href).href
const labels = { single: '单选', multiple: '多选', judgement: '判断', completion: '填空', image: '图片' }
const readyTypes = computed(() => health.value?.ready_question_types.map(type => labels[type] || type).join(' · '))
const imageReady = computed(() => health.value?.ready_question_types.includes('image'))
const steps = computed(() => setupSteps(health.value, answerConfigured.value))

async function load() {
  error.value = ''
  loading.value = true
  try {
    const [summary, auth] = await Promise.all([api.get('/api/health'), api.get('/api/auth/status')])
    health.value = summary.data
    answerConfigured.value = auth.data.answer_configured
  } catch (failure) {
    error.value = errorMessage(failure, '暂时无法获取服务状态')
  } finally {
    loading.value = false
  }
}

async function copyUrl() {
  try {
    await copyText(answerUrl)
    ElMessage.success('已复制接口地址')
  } catch {
    ElMessage.warning('请选中接口地址并手动复制')
  }
}

onMounted(load)
</script>

<style scoped>
.overview-error { margin-bottom: 16px; }
.overview-hero { position: relative; isolation: isolate; overflow: hidden; display: grid; grid-template-columns: minmax(0, 1fr) minmax(230px, 42%); align-items: center; padding: 30px 34px; min-height: 218px; border: 1px solid var(--line); border-radius: var(--radius-panel); color: var(--hero-ink); background: var(--hero-surface); }
.overview-hero::before { content: ''; position: absolute; inset: 0 0 0 38%; z-index: -1; background: radial-gradient(ellipse at 80% 80%, var(--hero-glow), transparent 68%), radial-gradient(circle, var(--hero-line) 1px, transparent 1.5px) 0 0 / 20px 20px; mask-image: linear-gradient(90deg, transparent, #000 42%); }
.hero-content h2 { margin: 0; font-size: clamp(24px, 3.6vw, 39px); line-height: 1.22; letter-spacing: -.04em; }
.hero-content > p { margin: 11px 0 20px; color: var(--hero-muted); max-width: 29em; }
.hero-primary, .hero-secondary { display: inline-flex; align-items: center; gap: 8px; padding: 8px 13px; border-radius: var(--radius-control); font-weight: 650; }
.hero-primary { background: var(--primary-button); color: var(--primary-button-ink); }
.hero-primary:hover { background: var(--el-color-primary-dark-2); }
.hero-secondary { border: 1px solid var(--hero-line); color: var(--hero-ink); }
.hero-secondary:hover { background: var(--hero-node); }
.diagram { display: flex; align-items: center; justify-content: center; padding-left: 16px; }
.diagram-node { display: grid; justify-items: center; gap: 6px; min-width: 68px; padding: 12px 9px; border: 1px solid var(--hero-line); border-radius: var(--radius-panel); color: var(--hero-ink); background: var(--hero-node); font: 500 12px var(--mono); white-space: nowrap; }
.diagram-node .el-icon { font-size: 21px; }
.diagram-api { background: var(--hero-node-active); padding: 17px 12px; }
.diagram-line { width: clamp(10px, 3vw, 43px); border-top: 1px dashed var(--hero-line); }
.metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 15px; margin: 18px 0; }
.metric { padding: 17px 19px; }
.metric-label { display: flex; align-items: center; gap: 9px; }
.metric-label h2 { color: var(--muted); font-size: 14px; font-weight: 650; }
.metric-icon { display: grid; place-items: center; width: 30px; height: 30px; border-radius: var(--radius-control); background: var(--wash); color: var(--accent); font-size: 16px; }
.metric-value { margin-top: 8px; font: 700 31px/1.2 'DM Sans', sans-serif; }
.metric-value small { color: var(--muted); font-size: 15px; font-weight: 500; }
.metric-word { color: var(--status-color, var(--ink)); font-size: 25px; font-weight: 700; line-height: 1.47; }
.metric p { font-size: 12px; color: var(--muted); margin: 6px 0 0; }
.overview-bottom { display: grid; grid-template-columns: 1.35fr 1fr; gap: 15px; }
.setup-list { list-style: none; padding: 0; margin: 0; }
.setup-list li { padding: 13px 0; border-top: 1px solid var(--line); display: grid; align-items: center; grid-template-columns: auto minmax(0, 1fr) auto; gap: 11px; }
.setup-list li:last-child { padding-bottom: 0; }
.step-icon { display: grid; place-items: center; width: 28px; height: 28px; border: 1px solid var(--line); background: var(--canvas); color: var(--muted); border-radius: 50%; }
.step-icon.done { background: var(--status-success-bg); color: var(--status-success-ink); border-color: transparent; }
.step-link { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; }
.method { color: var(--accent); font: 600 12px var(--mono); background: var(--wash); padding: 5px 8px; border-radius: 6px; }
.endpoint .inline-code { display: block; padding: 10px; margin-bottom: 11px; }
.endpoint .button-row { margin-top: 16px; }
@media (max-width: 1050px) { .overview-hero { padding: 25px; } }
@media (max-width: 650px) {
  .overview-hero { grid-template-columns: 1fr; min-height: unset; }
  .diagram { display: none; }
  .metrics { grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 8px; }
  .metric { padding: 13px; }
  .overview-bottom { grid-template-columns: 1fr; }
}
</style>
