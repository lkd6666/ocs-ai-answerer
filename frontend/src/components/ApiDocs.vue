<template>
  <div>
    <div class="page-intro">
      <div><h1>接口文档</h1><p>答题请求、鉴权和管理接口。</p></div>
      <RouterLink to="/ocs"><el-button type="primary">生成 OCS 配置</el-button></RouterLink>
    </div>

    <div class="docs-grid">
      <section class="panel">
        <div class="panel-head"><h2>答题请求</h2><code class="inline-code">POST /api/answer</code></div>
        <p>请求体使用 JSON。题型支持 <code>single</code>、<code>multiple</code>、<code>judgement</code> 和 <code>completion</code>，兼容旧数字值 0、1、4 和 3。</p>
        <pre>{{ sample }}</pre>
        <p class="hint">图片使用 URL 或 Base64 Data URL。OCS 5.x 可同时传入 <code>suggestion_title</code> 和 <code>suggestion_options</code>，其中 <code>[图片1]</code> 对应 <code>images[0]</code>。</p>
      </section>

      <section class="panel">
        <div class="panel-head"><h2>鉴权</h2></div>
        <p>答题令牌可放在 <code>Authorization: Bearer &lt;令牌&gt;</code> 或 <code>X-API-Key: &lt;令牌&gt;</code> 请求头中。</p>
        <dl>
          <div><dt>答题令牌</dt><dd>调用 <code>/api/answer</code>，可在 OCS 接入页设置。</dd></div>
          <div><dt>管理密码</dt><dd>用于登录工作台，管理供应商、模型、设置和答题记录。</dd></div>
          <div><dt>401 / 403</dt><dd>缺少对应令牌或令牌无效。</dd></div>
          <div><dt>503</dt><dd>服务尚未设置答题令牌。</dd></div>
        </dl>
      </section>
    </div>

    <section class="panel docs-endpoints">
      <div class="panel-head"><h2>接口一览</h2></div>
      <dl>
        <div v-for="endpoint in endpoints" :key="endpoint.path">
          <dt><code>{{ endpoint.path }}</code></dt><dd>{{ endpoint.description }}</dd>
        </div>
      </dl>
      <p class="hint">成功的答题响应包含 <code>success</code>、<code>answer</code> 和 <code>ocs_format</code>。后者为 OCS 使用的 <code>[题目, 答案, 扩展信息]</code>。</p>
    </section>
  </div>
</template>

<script setup>
const sample = `curl "${window.location.origin}/api/answer" \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: YOUR_ANSWER_TOKEN" \\
  -d '{"question":"1 + 1 = ?","type":"single","options":["1","2"]}'`

const endpoints = [
  { path: 'GET /api/health', description: '检查服务和模型就绪情况' },
  { path: 'GET /api/providers', description: '读取供应商列表、密钥配置状态和所属模型数' },
  { path: 'GET /api/providers/<id>/catalog', description: '使用已保存的连接设置拉取供应商模型目录' },
  { path: 'POST /api/providers/<id>/models', description: '为供应商批量添加模型' },
  { path: 'GET /api/models', description: '读取模型列表和题型路由' },
  { path: 'POST /api/models/test/<id>', description: '测试已保存的文本或视觉模型' },
  { path: 'GET /api/question-banks', description: '读取用户题库列表、统计和匹配配置' },
  { path: 'POST /api/question-banks/import', description: '上传并解析导入 CSV、JSON 或 Excel 题库' },
  { path: 'POST /api/question-banks/test-match', description: '测试题目/选项相似度命中结果' },
  { path: 'GET /api/config', description: '读取服务设置' },
  { path: 'GET /api/csv', description: '获取分页答题记录' },
  { path: 'GET /api/auth/answer-tokens', description: '获取答题令牌状态和独立调用统计' },
  { path: 'POST /api/ocs/config', description: '校验答题令牌并导出题库配置' },
]
</script>

<style scoped>
.docs-grid { display: grid; grid-template-columns: 1.4fr 1fr; gap: 16px; }
.docs-endpoints { margin-top: 16px; }
p, dd { color: var(--muted); }
pre { padding: 15px; border-radius: 8px; background: var(--canvas); color: var(--ink); font-size: 12px; }
dl { margin: 0; }
dl div { padding: 8px 0; border-top: 1px solid var(--line); }
dt { font-weight: 650; }
dd { margin: 3px 0 0; }
@media (max-width: 740px) { .docs-grid { grid-template-columns: 1fr; } }
</style>
