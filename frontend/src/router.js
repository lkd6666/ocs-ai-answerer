import { createRouter, createWebHistory } from 'vue-router'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/config' },
    { path: '/config', component: () => import('./components/ConfigPanel.vue'), meta: { title: '服务概览' } },
    { path: '/setup', component: () => import('./components/SetupGuide.vue'), meta: { title: '配置引导' } },
    { path: '/providers', component: () => import('./components/ProviderManager.vue'), meta: { title: '供应商管理' } },
    { path: '/models', component: () => import('./components/ModelManager.vue'), meta: { title: '模型管理' } },
    { path: '/banks', component: () => import('./components/QuestionBankManager.vue'), meta: { title: '用户题库' } },
    { path: '/ocs', component: () => import('./components/OcsConnect.vue'), meta: { title: 'OCS 接入' } },
    { path: '/viewer', component: () => import('./components/DataViewer.vue'), meta: { title: '答题记录' } },
    { path: '/settings', component: () => import('./components/ServerSettings.vue'), meta: { title: '服务设置' } },
    { path: '/docs', component: () => import('./components/ApiDocs.vue'), meta: { title: '接口文档' } },
    { path: '/:pathMatch(.*)*', redirect: '/config' },
  ],
})
