<template>
  <div class="bank-page">
    <div class="page-intro">
      <div>
        <h1>用户题库</h1>
        <p>导入 CSV、JSON 或 Excel 题库，配置题目与选项相似度阈值；低于阈值时自动请求 AI。</p>
      </div>
      <div class="button-row">
        <el-button :icon="Search" @click="openTestDialog">匹配测试</el-button>
        <el-button :icon="Setting" @click="openSettingsDrawer">匹配设置</el-button>
        <el-button type="primary" :icon="Upload" @click="openImportDialog">导入题库</el-button>
      </div>
    </div>

    <el-alert v-if="error" :title="error" type="error" :closable="false" class="page-error" />

    <div class="summary-grid">
      <section class="panel summary-card">
        <h2>匹配状态</h2>
        <strong :class="settings.enabled ? 'status-success' : ''">{{ settings.enabled ? '已启用' : '已停用' }}</strong>
        <span>{{ formatNumber(summary.enabled_bank_count) }} / {{ formatNumber(summary.bank_count) }} 个题库启用</span>
      </section>
      <section class="panel summary-card">
        <h2>收录题目</h2>
        <strong>{{ formatNumber(summary.entry_count) }}</strong>
        <span>累计命中 {{ formatNumber(summary.total_match_count) }} 次</span>
      </section>
      <section class="panel summary-card">
        <h2>当前阈值策略</h2>
        <strong class="policy-text">{{ policySummary }}</strong>
        <span>{{ settings.skip_image_questions ? '含图片题直接请求 AI' : '含图片题也尝试匹配' }}</span>
      </section>
    </div>

    <section class="panel content-panel">
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane label="题库管理" name="banks">
          <div class="tab-toolbar">
            <span class="hint">命中时直接返回题库答案；低于阈值自动回退至 AI 模型。</span>
            <div class="button-row">
              <el-button size="small" :icon="Refresh" :loading="loading" @click="loadBanks">刷新</el-button>
              <el-button size="small" :icon="Plus" @click="openBankDialog()">新建空题库</el-button>
            </div>
          </div>

          <el-table v-loading="loading" :data="banks" :tooltip-options="tooltipOptions"
            empty-text="暂无用户题库，点击「导入题库」上传 CSV、JSON 或 Excel 文件。">
            <el-table-column label="题库名称" min-width="210" show-overflow-tooltip>
              <template #default="{ row }">
                <strong>{{ row.name }}</strong>
                <div class="cell-sub">{{ row.source_filename || '手动创建' }} · {{ formatSource(row.source_format) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="启用" width="84">
              <template #default="{ row }">
                <el-switch v-model="row.enabled" size="small" @change="toggleBankEnabled(row)" />
              </template>
            </el-table-column>
            <el-table-column label="优先级" width="86" prop="priority" />
            <el-table-column label="题目数" width="94">
              <template #default="{ row }">{{ formatNumber(row.entry_count) }}</template>
            </el-table-column>
            <el-table-column label="命中次数" width="96">
              <template #default="{ row }">{{ formatNumber(row.match_count) }}</template>
            </el-table-column>
            <el-table-column label="阈值" min-width="150">
              <template #default="{ row }">
                <span class="cell-sub">{{ formatBankThresholds(row) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" min-width="225">
              <template #default="{ row }">
                <div class="row-actions">
                  <el-button link type="primary" @click="browseBank(row)">浏览</el-button>
                  <el-dropdown trigger="click" @command="cmd => exportBank(row, cmd)">
                    <el-button link>导出</el-button>
                    <template #dropdown>
                      <el-dropdown-menu>
                        <el-dropdown-item command="json">导出 JSON</el-dropdown-item>
                        <el-dropdown-item command="csv">导出 CSV</el-dropdown-item>
                      </el-dropdown-menu>
                    </template>
                  </el-dropdown>
                  <el-button link @click="openBankDialog(row)">编辑</el-button>
                  <el-button link type="danger" @click="deleteBank(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="题目浏览" name="entries">
          <div class="tab-toolbar entries-toolbar">
            <div class="filter-group">
              <el-select v-model="entryFilters.bank_id" placeholder="全部题库" clearable style="width: 170px" @change="searchEntries">
                <el-option v-for="bank in banks" :key="bank.id" :label="bank.name" :value="bank.id" />
              </el-select>
              <el-select v-model="entryFilters.q_type" placeholder="全部题型" clearable style="width: 130px" @change="searchEntries">
                <el-option v-for="(label, code) in typeLabels" :key="code" :label="label" :value="code" />
              </el-select>
              <el-input v-model="entryFilters.search" :prefix-icon="Search" placeholder="搜索题目、选项或答案…"
                clearable style="width: 240px" @keyup.enter="searchEntries" @clear="searchEntries" />
              <el-button :icon="Search" @click="searchEntries">查询</el-button>
            </div>
            <el-button type="primary" plain size="small" :icon="Plus" :disabled="!banks.length" @click="openEntryDialog()">
              新增题目
            </el-button>
          </div>

          <el-table v-loading="entriesLoading" :data="entries" :tooltip-options="tooltipOptions" empty-text="暂无符合条件的题目。">
            <el-table-column label="题型" width="88">
              <template #default="{ row }">
                <el-tag size="small" :type="typeTagColor(row.q_type)">{{ typeLabels[row.q_type] || row.q_type }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="题目" prop="question" min-width="240" show-overflow-tooltip />
            <el-table-column label="选项" min-width="180" show-overflow-tooltip>
              <template #default="{ row }">{{ row.options?.length ? row.options.join(' | ') : '—' }}</template>
            </el-table-column>
            <el-table-column label="答案" prop="answer" min-width="140" show-overflow-tooltip />
            <el-table-column label="所属题库" prop="bank_name" width="130" show-overflow-tooltip />
            <el-table-column label="命中" prop="hit_count" width="68" />
            <el-table-column label="操作" width="120">
              <template #default="{ row }">
                <div class="row-actions">
                  <el-button link type="primary" @click="openEntryDialog(row)">编辑</el-button>
                  <el-button link type="danger" @click="deleteEntry(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>

          <el-pagination v-if="entryTotal > 0" v-model:current-page="entryPage" v-model:page-size="entryPageSize"
            :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" :total="entryTotal"
            class="pagination" @size-change="loadEntries" @current-change="loadEntries" />
        </el-tab-pane>
      </el-tabs>
    </section>

    <!-- 导入题库对话框 -->
    <el-dialog v-model="importOpen" title="导入用户题库" width="700px" destroy-on-close
      :close-on-click-modal="!importing" :close-on-press-escape="!importing" :show-close="!importing"
      @closed="resetImport">
      <el-alert v-if="importError" :title="importError" type="error" :closable="false" class="dialog-error" />

      <div class="upload-zone" :class="{ 'is-dragging': isDragging }"
        @dragover.prevent="isDragging = true" @dragleave.prevent="isDragging = false"
        @drop.prevent="onFileDrop" @click="fileInput?.click()">
        <input ref="fileInput" type="file" hidden
          accept=".csv,.tsv,.json,.jsonl,.ndjson,.xlsx,.xlsm,.xls" @change="onFileSelected" />
        <el-icon class="upload-icon"><Upload /></el-icon>
        <div v-if="importFile">
          <strong>{{ importFile.name }}</strong>
          <p class="hint">{{ formatBytes(importFile.size) }} · 点击或拖入其他文件重新选择</p>
        </div>
        <div v-else>
          <strong>点击选择或拖入题库文件</strong>
          <p class="hint">支持 CSV、TSV、JSON、JSONL、Excel（.xlsx / .xlsm）</p>
        </div>
      </div>

      <div class="template-row">
        <span class="hint">不确定格式？可下载示例模板：</span>
        <div class="button-row">
          <el-button link type="primary" @click.stop="downloadTemplate('csv')">CSV 模板</el-button>
          <el-button link type="primary" @click.stop="downloadTemplate('json')">JSON 模板</el-button>
        </div>
      </div>

      <div v-if="previewLoading" class="preview-loading" role="status">正在解析文件并检测列名…</div>

      <template v-if="preview">
        <el-alert v-for="(warning, idx) in preview.warnings" :key="idx" :title="warning"
          type="warning" :closable="false" class="dialog-warning" />

        <div class="preview-stats">
          <el-tag size="small">格式：{{ formatSource(preview.detected_format) }}</el-tag>
          <el-tag size="small" type="info">总计 {{ preview.total_rows }} 行</el-tag>
          <el-tag size="small" type="success">可导入 {{ preview.valid_count }} 题</el-tag>
          <el-tag v-if="preview.skipped_count" size="small" type="warning">跳过 {{ preview.skipped_count }} 行</el-tag>
        </div>

        <el-form label-position="top" class="import-form">
          <div class="field-grid">
            <el-form-item label="导入目标">
              <el-radio-group v-model="importOptions.target">
                <el-radio-button value="new">新建题库</el-radio-button>
                <el-radio-button value="existing" :disabled="!banks.length">追加到已有题库</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="重复题处理">
              <el-select v-model="importOptions.deduplicate">
                <el-option label="跳过重复" value="skip" />
                <el-option label="覆盖已有" value="overwrite" />
                <el-option label="全部保留" value="keep_all" />
              </el-select>
            </el-form-item>
            <el-form-item v-if="importOptions.target === 'new'" label="题库名称" required>
              <el-input v-model="importOptions.bank_name" placeholder="默认使用文件名" maxlength="100" />
            </el-form-item>
            <el-form-item v-else label="选择已有题库" required>
              <el-select v-model="importOptions.bank_id" placeholder="请选择题库">
                <el-option v-for="bank in banks" :key="bank.id" :label="bank.name" :value="bank.id" />
              </el-select>
            </el-form-item>
            <el-form-item v-if="preview.sheet_names?.length > 1" label="Excel 工作表">
              <el-select v-model="importOptions.sheet_name" @change="onSheetChange">
                <el-option v-for="name in preview.sheet_names" :key="name" :label="name" :value="name" />
              </el-select>
            </el-form-item>
            <el-form-item label="选项分隔符">
              <el-select v-model="importOptions.options_separator" @change="refreshPreview(true)">
                <el-option label="自动识别" value="auto" />
                <el-option label="换行" value="newline" />
                <el-option label="竖线 |" value="|" />
                <el-option label="分号 ;" value=";" />
                <el-option label="井号 #" value="#" />
              </el-select>
            </el-form-item>
            <el-form-item v-if="['csv', 'tsv', 'excel'].includes(preview.detected_format)" label="首行表头">
              <el-checkbox v-model="importOptions.has_header" @change="onHeaderModeChange">首行为列名</el-checkbox>
            </el-form-item>
          </div>

          <div v-if="preview.columns?.length" class="mapping-box">
            <div class="mapping-title">列映射（可按实际表头调整）</div>
            <div class="mapping-grid">
              <el-form-item label="题目列">
                <el-select v-model="mapping.question" clearable placeholder="必选" @change="onMappingChange">
                  <el-option v-for="col in preview.columns" :key="col" :label="col" :value="col" />
                </el-select>
              </el-form-item>
              <el-form-item label="答案列">
                <el-select v-model="mapping.answer" clearable placeholder="必选" @change="onMappingChange">
                  <el-option v-for="col in preview.columns" :key="col" :label="col" :value="col" />
                </el-select>
              </el-form-item>
              <el-form-item label="选项列（单列）">
                <el-select v-model="mapping.options" clearable placeholder="可选" @change="onSingleOptionColChange">
                  <el-option v-for="col in preview.columns" :key="col" :label="col" :value="col" />
                </el-select>
              </el-form-item>
              <el-form-item label="选项列（多列）">
                <el-select v-model="mapping.option_columns" multiple collapse-tags clearable
                  placeholder="如 A/B/C/D" @change="onMultiOptionColChange">
                  <el-option v-for="col in preview.columns" :key="col" :label="col" :value="col" />
                </el-select>
              </el-form-item>
              <el-form-item label="题型列">
                <el-select v-model="mapping.type" clearable placeholder="自动识别" @change="onMappingChange">
                  <el-option v-for="col in preview.columns" :key="col" :label="col" :value="col" />
                </el-select>
              </el-form-item>
              <el-form-item label="解析列">
                <el-select v-model="mapping.explanation" clearable placeholder="可选" @change="onMappingChange">
                  <el-option v-for="col in preview.columns" :key="col" :label="col" :value="col" />
                </el-select>
              </el-form-item>
            </div>
          </div>
        </el-form>

        <div v-if="preview.sample_items?.length" class="sample-preview">
          <div class="mapping-title">解析预览（前 {{ preview.sample_items.length }} 条）</div>
          <el-table :data="preview.sample_items" size="small" border max-height="230">
            <el-table-column label="题型" width="76">
              <template #default="{ row }">{{ typeLabels[row.q_type] || row.q_type }}</template>
            </el-table-column>
            <el-table-column label="题目" prop="question" min-width="180" show-overflow-tooltip />
            <el-table-column label="选项" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">{{ row.options?.length ? row.options.join(' | ') : '—' }}</template>
            </el-table-column>
            <el-table-column label="答案" prop="answer" min-width="110" show-overflow-tooltip />
          </el-table>
        </div>
      </template>

      <template #footer>
        <el-button :disabled="importing" @click="importOpen = false">取消</el-button>
        <el-button type="primary" :loading="importing" :disabled="!preview || preview.valid_count === 0"
          @click="confirmImport">
          导入 {{ preview?.valid_count || 0 }} 道题
        </el-button>
      </template>
    </el-dialog>

    <!-- 匹配设置抽屉 -->
    <el-drawer v-model="settingsOpen" title="题库匹配设置" size="min(100vw, 500px)"
      :close-on-click-modal="!savingSettings" :close-on-press-escape="!savingSettings">
      <el-alert v-if="settingsError" :title="settingsError" type="error" :closable="false" class="dialog-error" />
      <el-form label-position="top" :disabled="savingSettings">
        <el-form-item label="总开关">
          <el-switch v-model="settingsDraft.enabled" active-text="启用用户题库优先匹配" inactive-text="停用（全部请求 AI）" />
        </el-form-item>

        <el-form-item label="命中策略">
          <el-select v-model="settingsDraft.match_logic" style="width: 100%">
            <el-option label="题目与选项同时达标（推荐）" value="and" />
            <el-option label="仅匹配题目相似度" value="question_only" />
            <el-option label="题目或选项任一达标" value="or" />
          </el-select>
          <p v-if="settingsDraft.match_logic === 'or'" class="hint warning-hint">
            注意：「任一达标」可能在判断题等选项相同的不同题目上产生误命中，请谨慎使用。
          </p>
        </el-form-item>

        <el-form-item :label="`题目相似度阈值：${settingsDraft.question_match_threshold}%`">
          <div class="slider-row">
            <el-slider v-model="settingsDraft.question_match_threshold" :min="0" :max="100" :step="1" />
            <el-input-number v-model="settingsDraft.question_match_threshold" :min="0" :max="100" :step="1"
              size="small" controls-position="right" style="width: 88px" />
          </div>
          <p class="hint">低于该百分比时将直接请求 AI。设为 100% 表示要求标准化后完全一致。</p>
        </el-form-item>

        <el-form-item :label="`选项相似度阈值：${settingsDraft.option_match_threshold}%`">
          <div class="slider-row">
            <el-slider v-model="settingsDraft.option_match_threshold" :min="0" :max="100" :step="1"
              :disabled="settingsDraft.match_logic === 'question_only'" />
            <el-input-number v-model="settingsDraft.option_match_threshold" :min="0" :max="100" :step="1"
              size="small" controls-position="right" style="width: 88px"
              :disabled="settingsDraft.match_logic === 'question_only'" />
          </div>
          <p class="hint">采用无序一对一匹配，支持识别乱序选项；若题库条目无选项则仅校验题目。</p>
        </el-form-item>

        <el-form-item label="答案返回方式">
          <el-select v-model="settingsDraft.answer_mode" style="width: 100%">
            <el-option label="优先映射到当前题目选项文本（推荐，适配乱序）" value="match_options" />
            <el-option label="尽量直接返回题库原始答案" value="direct" />
          </el-select>
        </el-form-item>

        <div class="checkbox-list">
          <el-checkbox v-model="settingsDraft.enable_strict_guards">启用硬约束守卫（拦截数字/型号/否定词/互斥术语变体）</el-checkbox>
          <el-checkbox v-model="settingsDraft.normalize_latex">LaTeX 公式规范化（如 U_{d} → Ud、I_{T} → IT）</el-checkbox>
          <el-checkbox v-model="settingsDraft.allow_unique_answer_relax">题干高置信（≥95%）且答案唯一存在时忽略干扰项差异</el-checkbox>
          <el-checkbox v-model="settingsDraft.ignore_case">忽略英文大小写</el-checkbox>
          <el-checkbox v-model="settingsDraft.ignore_punctuation">忽略常见标点符号（保留 + - = 等运算符）</el-checkbox>
          <el-checkbox v-model="settingsDraft.normalize_whitespace">忽略多余空格与换行</el-checkbox>
          <el-checkbox v-model="settingsDraft.strip_option_prefixes">比较选项时忽略 A./B. 等前缀与独立字母行</el-checkbox>
          <el-checkbox v-model="settingsDraft.skip_image_questions">含图片题目跳过题库，直接请求 AI</el-checkbox>
          <el-checkbox v-model="settingsDraft.log_hits">将题库命中结果写入答题记录</el-checkbox>
          <el-checkbox v-model="settingsDraft.allow_partial_multiple">多选题允许部分选项命中返回（不建议）</el-checkbox>
        </div>

        <div class="rag-settings">
          <div class="mapping-title">RAG 题库辅助（未达直返阈值时）</div>
          <el-form-item>
            <el-switch v-model="settingsDraft.rag_enabled" active-text="注入相似参考题到 AI 提示词" inactive-text="关闭 RAG 辅助" />
          </el-form-item>
          <template v-if="settingsDraft.rag_enabled">
            <el-form-item :label="`参考题最低相关度：${settingsDraft.rag_min_score}%`">
              <div class="slider-row">
                <el-slider v-model="settingsDraft.rag_min_score" :min="0" :max="100" :step="1" />
                <el-input-number v-model="settingsDraft.rag_min_score" :min="0" :max="100" :step="1"
                  size="small" controls-position="right" style="width: 88px" />
              </div>
            </el-form-item>
            <el-form-item label="最多注入参考题数">
              <el-input-number v-model="settingsDraft.rag_top_k" :min="1" :max="5" :step="1" />
            </el-form-item>
          </template>
        </div>
      </el-form>
      <template #footer>
        <el-button :disabled="savingSettings" @click="settingsOpen = false">取消</el-button>
        <el-button type="primary" :loading="savingSettings" @click="saveSettings">保存设置</el-button>
      </template>
    </el-drawer>

    <!-- 新建/编辑题库对话框 -->
    <el-dialog v-model="bankDialogOpen" :title="editingBank ? '编辑题库' : '新建空题库'" width="480px" destroy-on-close>
      <el-alert v-if="bankDialogError" :title="bankDialogError" type="error" :closable="false" class="dialog-error" />
      <el-form label-position="top" @submit.prevent="saveBank">
        <el-form-item label="题库名称" required>
          <el-input v-model="bankDraft.name" maxlength="100" placeholder="例如 毛概期末复习" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="bankDraft.description" type="textarea" :rows="2" maxlength="500" placeholder="可选" />
        </el-form-item>
        <div class="field-grid">
          <el-form-item label="优先级（越大越优先）">
            <el-input-number v-model="bankDraft.priority" :step="1" style="width: 100%" />
          </el-form-item>
          <el-form-item label="启用状态">
            <el-switch v-model="bankDraft.enabled" active-text="启用" inactive-text="停用" />
          </el-form-item>
          <el-form-item label="独立题目阈值 %（留空用全局）">
            <el-input v-model="bankDraft.question_threshold" type="number" min="0" max="100" placeholder="默认跟随全局" />
          </el-form-item>
          <el-form-item label="独立选项阈值 %（留空用全局）">
            <el-input v-model="bankDraft.option_threshold" type="number" min="0" max="100" placeholder="默认跟随全局" />
          </el-form-item>
        </div>
      </el-form>
      <template #footer>
        <el-button @click="bankDialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="savingBank" @click="saveBank">保存</el-button>
      </template>
    </el-dialog>

    <!-- 新增/编辑题目对话框 -->
    <el-dialog v-model="entryDialogOpen" :title="editingEntry ? '编辑题目' : '新增题目'" width="560px" destroy-on-close>
      <el-alert v-if="entryDialogError" :title="entryDialogError" type="error" :closable="false" class="dialog-error" />
      <el-form label-position="top">
        <div class="field-grid">
          <el-form-item v-if="!editingEntry" label="所属题库" required>
            <el-select v-model="entryDraft.bank_id" style="width: 100%">
              <el-option v-for="bank in banks" :key="bank.id" :label="bank.name" :value="bank.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="题型">
            <el-select v-model="entryDraft.q_type" style="width: 100%">
              <el-option v-for="(label, code) in typeLabels" :key="code" :label="label" :value="code" />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item label="题目" required>
          <el-input v-model="entryDraft.question" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item v-if="entryDraft.q_type !== 'completion'" label="选项（每行一个，可留空）">
          <el-input v-model="entryDraft.options_text" type="textarea" :rows="4" placeholder="上海&#10;北京&#10;广州&#10;深圳" />
        </el-form-item>
        <el-form-item label="答案（多选题可用 # 分隔）" required>
          <el-input v-model="entryDraft.answer" type="textarea" :rows="2" />
        </el-form-item>
        <el-form-item label="解析（可选）">
          <el-input v-model="entryDraft.explanation" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="entryDialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="savingEntry" @click="saveEntry">保存</el-button>
      </template>
    </el-dialog>

    <!-- 匹配测试对话框 -->
    <el-dialog v-model="testOpen" title="题库匹配测试" width="660px" destroy-on-close>
      <el-alert v-if="testError" :title="testError" type="error" :closable="false" class="dialog-error" />
      <el-form label-position="top" @submit.prevent="runTestMatch">
        <div class="field-grid">
          <el-form-item label="题型">
            <el-select v-model="testForm.type" style="width: 100%">
              <el-option v-for="(label, code) in typeLabels" :key="code" :label="label" :value="code" />
            </el-select>
          </el-form-item>
          <el-form-item label="测试范围">
            <el-select v-model="testForm.bank_id" clearable placeholder="全部启用题库" style="width: 100%">
              <el-option v-for="bank in banks" :key="bank.id" :label="bank.name" :value="bank.id" />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item label="题目" required>
          <el-input v-model="testForm.question" type="textarea" :rows="2" placeholder="输入要测试的题目文本" />
        </el-form-item>
        <el-form-item v-if="testForm.type !== 'completion'" label="选项（每行一个，可选）">
          <el-input v-model="testForm.options_text" type="textarea" :rows="3" placeholder="例如：&#10;北京&#10;上海&#10;广州&#10;深圳" />
        </el-form-item>
        <el-button type="primary" :icon="Search" :loading="testing" @click="runTestMatch">开始测试</el-button>
      </el-form>

      <div v-if="testResult" class="test-result">
        <el-alert :type="testResult.matched ? 'success' : 'warning'" :closable="false"
          :title="testResult.matched
            ? `命中用户题库「${testResult.best_match.bank_name}」，直接返回：${testResult.best_match.resolved_answer}`
            : `未命中（将直接请求 AI）：${testResult.reason}`" />

        <div v-if="testResult.candidates?.length" class="candidate-list">
          <div class="mapping-title">最接近候选（最多 5 条）</div>
          <article v-for="cand in testResult.candidates" :key="cand.entry_id" class="candidate-card"
            :class="{ 'is-passed': cand.passed }">
            <div class="candidate-head">
              <strong>{{ cand.bank_name }}</strong>
              <div class="candidate-tags">
                <el-tag size="small" :type="cand.question_score >= cand.question_threshold ? 'success' : 'danger'">
                  题目 {{ cand.question_score }}% / ≥{{ cand.question_threshold }}%
                </el-tag>
                <el-tag v-if="cand.option_score !== null" size="small"
                  :type="cand.option_score >= cand.option_threshold ? 'success' : 'warning'">
                  选项 {{ cand.option_score }}% / ≥{{ cand.option_threshold }}%
                </el-tag>
                <el-tag v-if="cand.tfidf_score != null" size="small" type="info">
                  TF-IDF {{ cand.tfidf_score }}%
                </el-tag>
                <el-tag v-if="cand.guard_ok === false" size="small" type="danger">守卫拦截</el-tag>
                <el-tag v-if="cand.match_mode === 'unique_answer_relax'" size="small" type="warning">唯一答案放宽</el-tag>
                <el-tag size="small" :type="cand.passed ? 'success' : 'info'">
                  {{ cand.passed ? '通过' : '未通过' }}
                </el-tag>
              </div>
            </div>
            <p class="candidate-q">{{ cand.question }}</p>
            <p v-if="cand.options?.length" class="cell-sub">选项：{{ cand.options.join(' | ') }}</p>
            <p class="cell-sub">
              题库答案：<code>{{ cand.bank_answer }}</code>
              <template v-if="cand.resolved_answer && cand.resolved_answer !== cand.bank_answer">
                → 映射答案：<code>{{ cand.resolved_answer }}</code>
              </template>
            </p>
            <p v-if="!cand.passed && cand.reject_reason" class="reject-reason">{{ cand.reject_reason }}</p>
          </article>
        </div>

        <div v-if="!testResult.matched && testResult.rag_references?.length" class="candidate-list">
          <div class="mapping-title">将注入 AI 的 RAG 参考题（{{ testResult.rag_references.length }} 条）</div>
          <article v-for="ref in testResult.rag_references" :key="'rag-' + ref.entry_id" class="candidate-card">
            <div class="candidate-head">
              <strong>{{ ref.bank_name }}</strong>
              <div class="candidate-tags">
                <el-tag size="small" type="warning">相关度 {{ ref.score }}%</el-tag>
                <el-tag v-if="ref.guard_warning" size="small" type="danger">{{ ref.guard_warning }}</el-tag>
              </div>
            </div>
            <p class="candidate-q">{{ ref.question }}</p>
            <p v-if="ref.options?.length" class="cell-sub">选项：{{ ref.options.join(' | ') }}</p>
            <p class="cell-sub">参考答案：<code>{{ ref.answer_text }}</code></p>
          </article>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Plus, Refresh, Search, Setting, Upload } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api, { errorMessage } from '../utils/axios'

const typeLabels = { single: '单选题', multiple: '多选题', judgement: '判断题', completion: '填空题' }
const formatLabels = { csv: 'CSV', tsv: 'TSV', json: 'JSON', jsonl: 'JSONL', excel: 'Excel', manual: '手动' }
const tooltipOptions = { popperClass: 'workspace-tooltip' }
const numberFormat = new Intl.NumberFormat('zh-CN')
const formatNumber = value => numberFormat.format(value ?? 0)
const formatSource = value => formatLabels[value] || value || '未知'
const typeTagColor = type => ({ single: 'primary', multiple: 'success', judgement: 'danger', completion: 'warning' })[type] || 'info'
const formatBytes = bytes => bytes < 1024 ? `${bytes} B` : bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1024 / 1024).toFixed(2)} MB`

const activeTab = ref('banks')
const loading = ref(false)
const error = ref('')
const banks = ref([])
const summary = reactive({ enabled: true, bank_count: 0, enabled_bank_count: 0, entry_count: 0, total_match_count: 0 })
const settings = reactive({
  enabled: true,
  question_match_threshold: 80,
  option_match_threshold: 80,
  match_logic: 'and',
  ignore_case: true,
  ignore_punctuation: true,
  normalize_whitespace: true,
  normalize_latex: true,
  strip_option_prefixes: true,
  enable_strict_guards: true,
  allow_unique_answer_relax: true,
  answer_mode: 'match_options',
  skip_image_questions: true,
  allow_partial_multiple: false,
  log_hits: true,
  rag_enabled: true,
  rag_min_score: 40,
  rag_top_k: 3,
})

const policySummary = computed(() => {
  if (settings.match_logic === 'question_only') return `仅题目 ≥ ${settings.question_match_threshold}%`
  const joiner = settings.match_logic === 'or' ? '或' : '且'
  return `题 ≥ ${settings.question_match_threshold}% ${joiner} 选 ≥ ${settings.option_match_threshold}%`
})

function formatBankThresholds(bank) {
  const q = bank.question_threshold
  const o = bank.option_threshold
  if (q == null && o == null) return '跟随全局'
  const parts = []
  if (q != null) parts.push(`题 ${q}%`)
  if (o != null) parts.push(`选 ${o}%`)
  return parts.join(' / ')
}

async function loadBanks() {
  loading.value = true
  error.value = ''
  try {
    const { data } = await api.get('/api/question-banks')
    banks.value = data.banks || []
    Object.assign(summary, data.summary || {})
    Object.assign(settings, data.settings || {})
  } catch (failure) {
    error.value = errorMessage(failure, '无法读取用户题库')
  } finally {
    loading.value = false
  }
}

async function toggleBankEnabled(row) {
  try {
    await api.put(`/api/question-banks/${row.id}`, { enabled: row.enabled })
    ElMessage.success(row.enabled ? '已启用题库' : '已停用题库')
    await loadBanks()
  } catch (failure) {
    row.enabled = !row.enabled
    error.value = errorMessage(failure)
  }
}

// 题目浏览
const entriesLoading = ref(false)
const entries = ref([])
const entryTotal = ref(0)
const entryPage = ref(1)
const entryPageSize = ref(20)
const entryFilters = reactive({ bank_id: '', q_type: '', search: '' })

async function loadEntries() {
  entriesLoading.value = true
  try {
    const params = { page: entryPage.value, page_size: entryPageSize.value }
    if (entryFilters.bank_id) params.bank_id = entryFilters.bank_id
    if (entryFilters.q_type) params.type = entryFilters.q_type
    if (entryFilters.search.trim()) params.search = entryFilters.search.trim()
    const { data } = await api.get('/api/question-banks/entries', { params })
    entries.value = data.data || []
    entryTotal.value = data.total || 0
  } catch (failure) {
    error.value = errorMessage(failure, '读取题目列表失败')
  } finally {
    entriesLoading.value = false
  }
}

function searchEntries() {
  entryPage.value = 1
  loadEntries()
}

function onTabChange(name) {
  if (name === 'entries') loadEntries()
}

function browseBank(bank) {
  entryFilters.bank_id = bank.id
  entryPage.value = 1
  activeTab.value = 'entries'
  loadEntries()
}

// 导入题库
const importOpen = ref(false)
const importFile = ref(null)
const fileInput = ref(null)
const isDragging = ref(false)
const previewLoading = ref(false)
const importing = ref(false)
const importError = ref('')
const preview = ref(null)
const importOptions = reactive({
  target: 'new',
  bank_id: '',
  bank_name: '',
  deduplicate: 'skip',
  sheet_name: '',
  options_separator: 'auto',
  has_header: true,
})
const mapping = reactive({
  question: '',
  answer: '',
  options: '',
  option_columns: [],
  type: '',
  explanation: '',
})
let mappingTouched = false

function openImportDialog() {
  resetImport()
  importOpen.value = true
}

function resetImport() {
  importFile.value = null
  isDragging.value = false
  preview.value = null
  importError.value = ''
  mappingTouched = false
  importOptions.target = 'new'
  importOptions.bank_id = banks.value[0]?.id ?? ''
  importOptions.bank_name = ''
  importOptions.deduplicate = 'skip'
  importOptions.sheet_name = ''
  importOptions.options_separator = 'auto'
  importOptions.has_header = true
  mapping.question = ''
  mapping.answer = ''
  mapping.options = ''
  mapping.option_columns = []
  mapping.type = ''
  mapping.explanation = ''
}

function onFileSelected(event) {
  const file = event.target.files?.[0]
  if (file) selectFile(file)
  event.target.value = ''
}

function onFileDrop(event) {
  isDragging.value = false
  const file = event.dataTransfer?.files?.[0]
  if (file) selectFile(file)
}

function selectFile(file) {
  importFile.value = file
  importOptions.bank_name = file.name.replace(/\.[^.]+$/, '')
  importOptions.sheet_name = ''
  importOptions.has_header = true
  mappingTouched = false
  refreshPreview(false)
}

function onSheetChange() {
  mappingTouched = false
  refreshPreview(false)
}

function onHeaderModeChange() {
  mappingTouched = false
  refreshPreview(true)
}

function onMappingChange() {
  mappingTouched = true
  refreshPreview(true)
}

function onSingleOptionColChange(val) {
  if (val) mapping.option_columns = []
  mappingTouched = true
  refreshPreview(true)
}

function onMultiOptionColChange(val) {
  if (val?.length) mapping.options = ''
  mappingTouched = true
  refreshPreview(true)
}

function buildImportFormData(includeOptions) {
  const form = new FormData()
  form.append('file', importFile.value)
  if (importOptions.sheet_name) form.append('sheet_name', importOptions.sheet_name)
  form.append('options_separator', importOptions.options_separator)
  if (includeOptions) {
    form.append('has_header', String(importOptions.has_header))
    if (mappingTouched) {
      form.append('column_mapping', JSON.stringify({
        question: mapping.question || null,
        answer: mapping.answer || null,
        options: mapping.options || null,
        option_columns: mapping.option_columns || [],
        type: mapping.type || null,
        explanation: mapping.explanation || null,
      }))
    }
  }
  return form
}

async function refreshPreview(includeOptions = true) {
  if (!importFile.value) return
  previewLoading.value = true
  importError.value = ''
  try {
    const form = buildImportFormData(Boolean(includeOptions))
    const { data } = await api.post('/api/question-banks/import/preview', form)
    preview.value = data
    if (!importOptions.sheet_name && data.selected_sheet) {
      importOptions.sheet_name = data.selected_sheet
    }
    const eff = data.effective_mapping || {}
    if (!mappingTouched) {
      mapping.question = eff.question || ''
      mapping.answer = eff.answer || ''
      mapping.options = eff.options || ''
      mapping.option_columns = eff.option_columns || []
      mapping.type = eff.type || ''
      mapping.explanation = eff.explanation || ''
    }
  } catch (failure) {
    preview.value = null
    importError.value = errorMessage(failure, '解析题库文件失败')
  } finally {
    previewLoading.value = false
  }
}

async function confirmImport() {
  if (!importFile.value || importing.value) return
  if (importOptions.target === 'existing' && !importOptions.bank_id) {
    importError.value = '请选择要追加的目标题库'
    return
  }
  importing.value = true
  importError.value = ''
  try {
    const form = buildImportFormData(true)
    form.append('deduplicate', importOptions.deduplicate)
    if (importOptions.target === 'existing') {
      form.append('bank_id', String(importOptions.bank_id))
    } else {
      form.append('bank_name', importOptions.bank_name.trim())
    }
    const { data } = await api.post('/api/question-banks/import', form)
    importOpen.value = false
    const parts = [`新增 ${data.imported} 题`]
    if (data.updated) parts.push(`更新 ${data.updated} 题`)
    if (data.skipped) parts.push(`跳过 ${data.skipped} 题`)
    ElMessage.success(`导入完成：${parts.join('，')}`)
    await loadBanks()
    if (activeTab.value === 'entries') await loadEntries()
  } catch (failure) {
    importError.value = errorMessage(failure, '导入题库失败')
  } finally {
    importing.value = false
  }
}

async function triggerDownload(url, fallbackName) {
  const response = await api.get(url, { responseType: 'blob' })
  const disposition = response.headers['content-disposition'] || ''
  const utfMatch = disposition.match(/filename\*=UTF-8''([^;]+)/i)
  const plainMatch = disposition.match(/filename="([^"]+)"/i)
  const filename = utfMatch ? decodeURIComponent(utfMatch[1]) : (plainMatch?.[1] || fallbackName)
  const blobUrl = URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = blobUrl
  link.download = filename
  link.click()
  URL.revokeObjectURL(blobUrl)
}

async function downloadTemplate(format) {
  try {
    await triggerDownload(`/api/question-banks/template?format=${format}`, `question_bank_template.${format}`)
  } catch (failure) {
    ElMessage.error(errorMessage(failure, '下载模板失败'))
  }
}

async function exportBank(bank, format) {
  try {
    await triggerDownload(`/api/question-banks/${bank.id}/export?format=${format}`, `${bank.name}.${format}`)
    ElMessage.success(`已导出 ${format.toUpperCase()} 题库`)
  } catch (failure) {
    ElMessage.error(errorMessage(failure, '导出题库失败'))
  }
}

// 匹配设置
const settingsOpen = ref(false)
const savingSettings = ref(false)
const settingsError = ref('')
const settingsDraft = reactive({ ...settings })

function openSettingsDrawer() {
  Object.assign(settingsDraft, settings)
  settingsError.value = ''
  settingsOpen.value = true
}

async function saveSettings() {
  savingSettings.value = true
  settingsError.value = ''
  try {
    const { data } = await api.put('/api/question-banks/settings', { ...settingsDraft })
    Object.assign(settings, data.settings)
    summary.enabled = settings.enabled
    settingsOpen.value = false
    ElMessage.success('匹配设置已保存')
  } catch (failure) {
    settingsError.value = errorMessage(failure)
  } finally {
    savingSettings.value = false
  }
}

// 新建/编辑题库
const bankDialogOpen = ref(false)
const editingBank = ref(null)
const savingBank = ref(false)
const bankDialogError = ref('')
const bankDraft = reactive({
  name: '', description: '', enabled: true, priority: 0, question_threshold: '', option_threshold: '',
})

function openBankDialog(bank = null) {
  editingBank.value = bank
  bankDialogError.value = ''
  bankDraft.name = bank?.name ?? ''
  bankDraft.description = bank?.description ?? ''
  bankDraft.enabled = bank?.enabled ?? true
  bankDraft.priority = bank?.priority ?? 0
  bankDraft.question_threshold = bank?.question_threshold ?? ''
  bankDraft.option_threshold = bank?.option_threshold ?? ''
  bankDialogOpen.value = true
}

async function saveBank() {
  if (!bankDraft.name.trim()) {
    bankDialogError.value = '请输入题库名称'
    return
  }
  savingBank.value = true
  bankDialogError.value = ''
  const payload = {
    name: bankDraft.name.trim(),
    description: bankDraft.description.trim(),
    enabled: bankDraft.enabled,
    priority: bankDraft.priority,
    question_threshold: bankDraft.question_threshold === '' ? null : bankDraft.question_threshold,
    option_threshold: bankDraft.option_threshold === '' ? null : bankDraft.option_threshold,
  }
  try {
    if (editingBank.value) {
      await api.put(`/api/question-banks/${editingBank.value.id}`, payload)
      ElMessage.success('题库已更新')
    } else {
      await api.post('/api/question-banks', payload)
      ElMessage.success('题库已创建')
    }
    bankDialogOpen.value = false
    await loadBanks()
  } catch (failure) {
    bankDialogError.value = errorMessage(failure)
  } finally {
    savingBank.value = false
  }
}

async function deleteBank(bank) {
  try {
    await ElMessageBox.confirm(`将同时删除该题库中的 ${bank.entry_count} 道题目，无法恢复。`, `删除「${bank.name}」`, {
      type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消',
    })
  } catch { return }
  try {
    await api.delete(`/api/question-banks/${bank.id}`)
    ElMessage.success('题库已删除')
    if (entryFilters.bank_id === bank.id) entryFilters.bank_id = ''
    await loadBanks()
    if (activeTab.value === 'entries') await loadEntries()
  } catch (failure) {
    error.value = errorMessage(failure)
  }
}

// 新增/编辑题目
const entryDialogOpen = ref(false)
const editingEntry = ref(null)
const savingEntry = ref(false)
const entryDialogError = ref('')
const entryDraft = reactive({
  bank_id: '', q_type: 'single', question: '', options_text: '', answer: '', explanation: '',
})

function openEntryDialog(entry = null) {
  editingEntry.value = entry
  entryDialogError.value = ''
  entryDraft.bank_id = entry?.bank_id ?? (entryFilters.bank_id || banks.value[0]?.id || '')
  entryDraft.q_type = entry?.q_type && typeLabels[entry.q_type] ? entry.q_type : 'single'
  entryDraft.question = entry?.question ?? ''
  entryDraft.options_text = entry?.options?.join('\n') ?? ''
  entryDraft.answer = entry?.answer ?? ''
  entryDraft.explanation = entry?.explanation ?? ''
  entryDialogOpen.value = true
}

async function saveEntry() {
  if (!entryDraft.question.trim() || !entryDraft.answer.trim()) {
    entryDialogError.value = '请填写题目和答案'
    return
  }
  savingEntry.value = true
  entryDialogError.value = ''
  const options = entryDraft.q_type === 'completion'
    ? []
    : entryDraft.options_text.split('\n').map(line => line.trim()).filter(Boolean)
  const payload = {
    q_type: entryDraft.q_type,
    question: entryDraft.question.trim(),
    options,
    answer: entryDraft.answer.trim(),
    explanation: entryDraft.explanation.trim(),
  }
  try {
    if (editingEntry.value) {
      await api.put(`/api/question-banks/entries/${editingEntry.value.id}`, payload)
      ElMessage.success('题目已更新')
    } else {
      payload.bank_id = entryDraft.bank_id
      await api.post('/api/question-banks/entries', payload)
      ElMessage.success('题目已添加')
    }
    entryDialogOpen.value = false
    await Promise.all([loadBanks(), loadEntries()])
  } catch (failure) {
    entryDialogError.value = errorMessage(failure)
  } finally {
    savingEntry.value = false
  }
}

async function deleteEntry(entry) {
  try {
    await ElMessageBox.confirm('确定删除这道题目？', '删除题目', {
      type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消',
    })
  } catch { return }
  try {
    await api.delete(`/api/question-banks/entries/${entry.id}`)
    ElMessage.success('题目已删除')
    await Promise.all([loadBanks(), loadEntries()])
  } catch (failure) {
    error.value = errorMessage(failure)
  }
}

// 匹配测试
const testOpen = ref(false)
const testing = ref(false)
const testError = ref('')
const testResult = ref(null)
const testForm = reactive({ type: 'single', bank_id: '', question: '', options_text: '' })

function openTestDialog() {
  testError.value = ''
  testResult.value = null
  testOpen.value = true
}

async function runTestMatch() {
  if (!testForm.question.trim()) {
    testError.value = '请输入待测试的题目'
    return
  }
  testing.value = true
  testError.value = ''
  testResult.value = null
  try {
    const options = testForm.type === 'completion'
      ? []
      : testForm.options_text.split('\n').map(line => line.trim()).filter(Boolean)
    const { data } = await api.post('/api/question-banks/test-match', {
      type: testForm.type,
      bank_id: testForm.bank_id || null,
      question: testForm.question.trim(),
      options,
    })
    testResult.value = data
  } catch (failure) {
    testError.value = errorMessage(failure)
  } finally {
    testing.value = false
  }
}

onMounted(loadBanks)
</script>

<style scoped>
.page-error, .dialog-error, .dialog-warning { margin-bottom: 12px; }
.summary-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-bottom: 15px; }
.summary-card { padding: 17px 20px; display: grid; align-content: start; gap: 4px; }
.summary-card h2 { font-size: 13px; font-weight: 600; color: var(--muted); }
.summary-card strong { font: 700 26px/1.22 'DM Sans', sans-serif; color: var(--status-color, var(--ink)); }
.summary-card strong.policy-text { font-size: 20px; line-height: 1.38; }
.summary-card span { color: var(--muted); font-size: 12px; }
.content-panel { padding-top: 14px; }
.content-panel :deep(.el-table) { --el-table-header-bg-color: var(--canvas); }
.tab-toolbar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
.filter-group { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.cell-sub { color: var(--muted); font-size: 12px; margin-top: 2px; }
.row-actions { display: flex; align-items: center; gap: 12px; }
.row-actions .el-button + .el-button { margin-left: 0; }
.pagination { margin-top: 16px; justify-content: center; }

.upload-zone {
  display: grid; justify-items: center; text-align: center; gap: 6px; padding: 26px 16px;
  border: 1px dashed var(--line); border-radius: var(--radius-panel); background: var(--field-surface);
  cursor: pointer; transition: border-color var(--motion-fast) ease, background-color var(--motion-fast) ease;
}
.upload-zone:hover, .upload-zone.is-dragging { border-color: var(--accent); background: var(--wash); }
.upload-icon { font-size: 28px; color: var(--accent); }
.template-row { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin: 10px 0 14px; }
.preview-loading { color: var(--muted); font-size: 13px; padding: 12px 0; }
.preview-stats { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
.import-form { margin-top: 6px; }
.mapping-box { padding: 12px 14px 4px; border: 1px solid var(--line); border-radius: var(--radius-control); background: var(--canvas); margin-bottom: 14px; }
.mapping-title { font-size: 13px; font-weight: 650; margin-bottom: 10px; }
.mapping-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 12px; }
.sample-preview { margin-top: 4px; }

.slider-row { display: flex; align-items: center; gap: 14px; width: 100%; }
.slider-row .el-slider { flex: 1; }
.checkbox-list { display: grid; justify-items: start; gap: 4px; }
.rag-settings { margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--line); }
.warning-hint { color: var(--status-warning-ink); }

.test-result { margin-top: 16px; display: grid; gap: 12px; }
.candidate-list { display: grid; gap: 8px; }
.candidate-card { padding: 12px; border: 1px solid var(--line); border-radius: var(--radius-control); background: var(--canvas); }
.candidate-card.is-passed { border-color: var(--status-success-ink); }
.candidate-head { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; }
.candidate-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.candidate-q { margin: 8px 0 4px; font-weight: 600; }
.reject-reason { margin: 6px 0 0; color: var(--error-ink); font-size: 12px; }

@media (max-width: 720px) {
  .summary-grid { grid-template-columns: 1fr; gap: 10px; }
  .mapping-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 520px) {
  .mapping-grid { grid-template-columns: 1fr; }
}
</style>
