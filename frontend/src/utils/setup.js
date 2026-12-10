export function setupSteps(health, answerConfigured) {
  return [
    {
      title: '连接供应商', action: '管理供应商', path: '/providers',
      detail: '选用厂商模板或自定义协议和地址，再保存连接设置。',
      done: health?.configured_provider_count > 0,
    },
    {
      title: '添加并测试模型', action: '管理模型', path: '/models',
      detail: '在供应商页面批量添加模型，在模型管理中设置图片能力并测试调用。',
      done: health?.enabled_model_count > 0,
    },
    {
      title: '设置题型路由', action: '设置路由', path: '/models', query: { tab: 'routing' },
      detail: '为要使用的题型按顺序添加主用和备用模型。图片题选择支持图片输入的模型。',
      done: !!health?.api_configured,
    },
    {
      title: '接入 OCS', action: '管理答题令牌', path: '/ocs',
      detail: '创建答题令牌，在对应行点击「配置」，把复制的 JSON 粘贴到 OCS 的题库配置。',
      done: !!answerConfigured,
    },
  ]
}
