<template>
  <div v-if="checking" class="startup" role="status">正在连接题库服务…</div>
  <AuthDialog v-else-if="!signedIn" :status="authStatus" :dark="activeTheme === 'dark'"
    @authenticated="signIn" @toggle-theme="setTheme(activeTheme === 'dark' ? 'light' : 'dark')" />
  <div v-else class="workspace">
    <aside class="sidebar">
      <RouterLink class="brand" to="/config">
        <span class="brand-mark"><el-icon><Connection /></el-icon></span>
        <span><strong>OCS</strong><small>题库工作台</small></span>
      </RouterLink>

      <nav class="navigation" aria-label="工作台">
        <RouterLink v-for="item in primary" :key="item.path" :to="item.path" class="nav-item">
          <el-icon><component :is="item.icon" /></el-icon>{{ item.label }}
        </RouterLink>
        <div class="nav-divider"></div>
        <RouterLink v-for="item in secondary" :key="item.path" :to="item.path" class="nav-item">
          <el-icon><component :is="item.icon" /></el-icon>{{ item.label }}
        </RouterLink>
      </nav>

      <a class="upstream-link" href="https://docs.ocsjs.com/docs/other/api" target="_blank" rel="noreferrer">
        <el-icon><Link /></el-icon> OCS 开发文档 <span>↗</span>
      </a>
    </aside>

    <div class="workspace-main">
      <header class="topbar">
        <div class="breadcrumb"><span>工作台</span><span aria-hidden="true">/</span><strong>{{ route.meta.title }}</strong></div>
        <div class="top-actions">
          <span :class="['service-badge', { 'is-offline': !online }]"><i></i>{{ online ? '服务在线' : '服务离线' }}</span>
          <el-dropdown trigger="click" @command="setTheme">
            <button class="icon-button" aria-label="切换配色"><el-icon><component :is="themeIcon" /></el-icon></button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="auto">跟随系统</el-dropdown-item>
                <el-dropdown-item command="light">浅色</el-dropdown-item>
                <el-dropdown-item command="dark">深色</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <button class="icon-button" title="退出登录" aria-label="退出登录" @click="signOut">
            <el-icon><SwitchButton /></el-icon>
          </button>
        </div>
      </header>

      <main class="main-content">
        <RouterLink v-if="route.query.setup && route.path !== '/setup'" class="guide-link" to="/setup">← 返回配置引导</RouterLink>
        <RouterView v-slot="{ Component }">
          <Transition name="workspace-page" mode="out-in">
            <component :is="Component" />
          </Transition>
        </RouterView>
      </main>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, provide, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Collection, Connection, Grid, Link, Histogram, Document, Setting, Monitor, Sunny, Moon, Odometer, Guide } from '@element-plus/icons-vue'
import AuthDialog from './components/AuthDialog.vue'
import api from './utils/axios'
import { clearApiKey, getApiKey, saveApiKey } from './utils/auth'
import { getThemeMode, saveThemeMode, getActualTheme, applyTheme, watchSystemTheme } from './utils/theme'

const primary = [
  { path: '/config', label: '服务概览', icon: Odometer },
  { path: '/providers', label: '供应商管理', icon: Connection },
  { path: '/models', label: '模型管理', icon: Grid },
  { path: '/banks', label: '用户题库', icon: Collection },
  { path: '/ocs', label: 'OCS 接入', icon: Link },
  { path: '/viewer', label: '答题记录', icon: Histogram },
]
const secondary = [
  { path: '/setup', label: '配置引导', icon: Guide },
  { path: '/settings', label: '服务设置', icon: Setting },
  { path: '/docs', label: '接口文档', icon: Document },
]
const route = useRoute()
const router = useRouter()
const checking = ref(true)
const signedIn = ref(false)
const online = ref(false)
const authStatus = ref(null)
const theme = ref(getThemeMode())
const activeTheme = ref(getActualTheme(theme.value))
provide('workspaceTheme', activeTheme)
const themeIcon = computed(() => ({ auto: Monitor, light: Sunny, dark: Moon })[theme.value] || Monitor)
let healthInterval
let stopWatchingTheme

function setTheme(mode) {
  theme.value = mode
  saveThemeMode(mode)
  syncTheme()
}

function syncTheme() {
  activeTheme.value = getActualTheme(theme.value)
  applyTheme(activeTheme.value)
}

async function refreshStatus() {
  try {
    const { data } = await api.get('/api/auth/status', { timeout: 4000 })
    authStatus.value = data
    online.value = true
  } catch {
    online.value = false
  }
}

async function openInitialGuide() {
  if (route.path !== '/config') return
  try {
    const { data } = await api.get('/api/health', { timeout: 4000 })
    if (signedIn.value && route.path === '/config' && data.configured_provider_count === 0) {
      await router.replace('/setup')
    }
  } catch {
    // 服务概览仍可展示连接错误。
  }
}

function signIn(token) {
  saveApiKey(token)
  signedIn.value = true
  refreshStatus()
  openInitialGuide()
}

function signOut() {
  clearApiKey()
  signedIn.value = false
  refreshStatus()
}

onMounted(async () => {
  syncTheme()
  stopWatchingTheme = watchSystemTheme(syncTheme)
  window.addEventListener('auth-required', signOut)
  await Promise.all([refreshStatus(), router.isReady()])
  if (getApiKey() && online.value) {
    try {
      await api.post('/api/auth/verify', {}, { skipAuthRedirect: true, timeout: 4000 })
      signedIn.value = true
      await openInitialGuide()
    } catch (error) {
      if ([401, 403].includes(error.response?.status)) clearApiKey()
    }
  }
  checking.value = false
  healthInterval = window.setInterval(refreshStatus, 30000)
})

onUnmounted(() => {
  window.removeEventListener('auth-required', signOut)
  window.clearInterval(healthInterval)
  stopWatchingTheme?.()
})
</script>

<style scoped>
.workspace { min-height: 100vh; display: grid; grid-template-columns: 228px minmax(0, 1fr); }
.sidebar { position: sticky; inset-block-start: 0; height: 100dvh; display: flex; flex-direction: column; background: var(--surface); border-right: 1px solid var(--line); padding: 26px 16px 18px; }
.brand { display: flex; gap: 12px; align-items: center; padding: 0 8px; margin-bottom: 41px; color: var(--ink); }
.brand strong, .brand small { display: block; }
.brand strong { font: 700 19px/1.18 'DM Sans', sans-serif; letter-spacing: -.03em; }
.brand small { margin-top: 2px; font-size: 12px; color: var(--muted); }
.navigation { display: grid; gap: 4px; }
.nav-item { display: flex; align-items: center; gap: 11px; padding: 11px 12px; border-radius: var(--radius-control); font-size: 14px; color: var(--muted); font-weight: 560; white-space: nowrap; }
.nav-item .el-icon { font-size: 17px; }
.nav-item:hover, .nav-item.router-link-active { background: var(--wash); color: var(--accent); }
.nav-item.router-link-active { font-weight: 700; }
.nav-divider { height: 1px; margin: 12px 7px; background: var(--line); }
.upstream-link { margin-top: auto; display: flex; align-items: center; gap: 8px; padding: 9px 8px; font-size: 12px; color: var(--muted); }
.upstream-link:hover { color: var(--accent); }
.upstream-link span { margin-left: auto; }
.topbar { min-height: 65px; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 9px clamp(16px, 4vw, 46px); background: var(--surface); border-bottom: 1px solid var(--line); }
.breadcrumb, .top-actions { display: flex; gap: 12px; align-items: center; }
.breadcrumb { font-size: 13px; color: var(--muted); }
.breadcrumb strong { color: var(--ink); }
.main-content { padding: 34px clamp(16px, 4vw, 46px) 50px; max-width: 1450px; margin: 0 auto; }
.guide-link { display: inline-block; margin-bottom: 14px; font-size: 13px; }
.startup { min-height: 100dvh; display: grid; place-items: center; color: var(--muted); }
@media (max-width: 780px) {
  .workspace { grid-template-columns: minmax(0, 1fr); }
  .sidebar { position: static; height: auto; padding: 12px 16px; gap: 10px; border-right: 0; border-bottom: 1px solid var(--line); }
  .brand { padding: 0; margin: 0; }
  .brand strong, .brand small { display: inline; margin-right: 7px; }
  .navigation { display: flex; overflow-x: auto; }
  .nav-item { padding: 7px 9px; font-size: 13px; gap: 5px; }
  .nav-divider, .upstream-link { display: none; }
  .topbar { min-height: 52px; }
  .main-content { padding-top: 22px; }
}
</style>
