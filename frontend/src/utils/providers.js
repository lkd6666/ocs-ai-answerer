export const protocols = {
  chat_completions: 'OpenAI Chat Completions',
  responses: 'OpenAI Responses',
  anthropic_messages: 'Claude Messages',
  gemini_generate_content: 'Gemini generateContent',
  openai_compat: 'OpenAI 自动识别',
}

export const providerPresets = [
  {
    id: 'deepseek', name: 'DeepSeek', base_url: 'https://api.deepseek.com',
    docs: 'https://api-docs.deepseek.com/',
  },
  {
    id: 'bailian', name: '阿里云百炼', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    docs: 'https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope',
  },
  {
    id: 'ark', name: '火山方舟', base_url: 'https://ark.cn-beijing.volces.com/api/v3',
    docs: 'https://www.volcengine.com/docs/82379/1330626',
  },
  {
    id: 'siliconflow', name: '硅基流动', base_url: 'https://api.siliconflow.cn/v1',
    docs: 'https://docs.siliconflow.cn/docs/api/chat-completions-post',
  },
  {
    id: 'kimi', name: 'Kimi（月之暗面）', base_url: 'https://api.moonshot.cn/v1',
    docs: 'https://platform.kimi.com/docs/api/chat',
  },
  {
    id: 'openai', name: 'OpenAI', base_url: 'https://api.openai.com/v1', api_protocol: 'openai_compat',
    docs: 'https://platform.openai.com/docs/api-reference',
  },
  {
    id: 'anthropic', name: 'Anthropic', base_url: 'https://api.anthropic.com/v1', api_protocol: 'anthropic_messages',
    docs: 'https://platform.claude.com/docs/en/api/messages/create',
  },
  {
    id: 'gemini', name: 'Google Gemini', base_url: 'https://generativelanguage.googleapis.com/v1beta',
    api_protocol: 'gemini_generate_content', docs: 'https://ai.google.dev/api/generate-content',
  },
]
