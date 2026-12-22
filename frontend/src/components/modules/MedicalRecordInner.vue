<!-- 病历详情页 - 全宽饱满设计 -->
<template>
<div class="mri-wrapper">
  <div class="mri-container" v-loading="loading" element-loading-text="加载病历详情...">
    <!-- 无权限 -->
    <div class="mri-empty" v-if="!loading && !hasPermission">
      <div class="empty-icon-large">🚫</div>
      <h2>无权查看</h2>
      <p>您没有权限查看此病历，只有患者本人和负责医师可以查看。</p>
      <button class="mri-btn-secondary" @click="goBack">← 返回列表</button>
    </div>

    <template v-else-if="!loading && medicalRecord">
      <!-- 顶部导航栏 -->
      <div class="mri-topbar">
        <button class="mri-btn-back" @click="goBack">← 返回列表</button>
        <div class="topbar-center">
          <h1 class="topbar-title">📋 病历详情</h1>
          <span class="topbar-id">{{ medicalRecord.medrecId }}</span>
          <span class="topbar-state" :class="'badge-' + medicalRecord.medrecState">
            {{ getStateText(medicalRecord.medrecState) }}
          </span>
        </div>
        <div class="topbar-actions">
          <button v-if="canEdit" class="mri-btn-edit" @click="editRecord">✏️ 修改病历</button>
          <button v-if="canEdit" class="mri-btn-delete" @click="deleteRecord">🗑️ 删除</button>
        </div>
      </div>

      <!-- 信息卡片区 -->
      <div class="mri-cards-row">
        <!-- 基本信息 -->
        <div class="mri-info-card">
          <div class="info-card-header">
            <span class="info-card-icon">👤</span>
            <h3>基本信息</h3>
          </div>
          <div class="info-grid-3">
            <div class="info-cell">
              <span class="info-label">患者姓名</span>
              <span class="info-value highlight">{{ medicalRecord.patientName }}</span>
            </div>
            <div class="info-cell">
              <span class="info-label">负责医师</span>
              <span class="info-value">{{ medicalRecord.doctorName }}</span>
            </div>
            <div class="info-cell">
              <span class="info-label">病历状态</span>
              <span class="info-value">
                <span class="state-dot" :class="'dot-' + medicalRecord.medrecState"></span>
                {{ getStateText(medicalRecord.medrecState) }}
              </span>
            </div>
            <div class="info-cell span-2">
              <span class="info-label">病历概要</span>
              <span class="info-value">{{ medicalRecord.medrecAbstract || '（无概要）' }}</span>
            </div>
            <div class="info-cell">
              <span class="info-label">创建时间</span>
              <span class="info-value">{{ formatTime(medicalRecord.medrecCreateTime) }}</span>
            </div>
            <div class="info-cell">
              <span class="info-label">最后修改</span>
              <span class="info-value">{{ formatTime(medicalRecord.medrecModifyTime) }}</span>
            </div>
          </div>
        </div>

        <!-- AI 辅助工具 -->
        <div v-if="userRole === 'doctor'" class="mri-ai-card">
          <div class="ai-card-header">
            <span class="info-card-icon">🤖</span>
            <h3>AI 辅助分析</h3>
          </div>
          <p class="ai-desc">通过证据工作台核对本地分析，并在患者授权后进行云端复核。</p>
          <div class="ai-buttons">
            <button class="ai-btn diagnosis" @click="$router.push({name: 'MultimodalDiagnosis', query: medicalRecord.medrecId.startsWith('MR-RPT-') ? {report: medicalRecord.medrecId.slice(3)} : {}})">
              <span class="ai-btn-icon">🧠</span>
              <div class="ai-btn-text">
                <strong>打开筛查证据</strong>
                <small>复核并发布医师报告</small>
              </div>
            </button>
          </div>
        </div>
      </div>

      <!-- 病历内容 -->
      <div class="mri-content-card">
        <div class="content-card-header">
          <span class="info-card-icon">📝</span>
          <h3>病历详细内容</h3>
        </div>
        <div class="markdown-body" v-html="renderedContent"></div>
      </div>
    </template>
  </div>

  <!-- AI 分析弹窗 -->
  <el-dialog v-model="mri_aiAncillaryAnalysisDialogVisible" :title="mri_aiAncillaryAnalysisTitle + ' — 分析结果'" width="65%" :close-on-click-modal="false" destroy-on-close>
    <div v-loading="mri_aiAncillaryAnalysisLoading" element-loading-text="AI 正在深度分析中，请稍候...">
      <div class="ai-result-wrapper" v-if="!mri_aiAncillaryAnalysisLoading && mri_aiAncillaryAnalysisResultRendered">
        <div class="ai-disclaimer">
          ⚠️ 以下分析由 AI 大模型生成，仅供医生参考，不构成最终诊断意见。
        </div>
        <div class="ai-result-content" v-html="mri_aiAncillaryAnalysisResultRendered"></div>
      </div>
    </div>
    <template #footer>
      <el-button @click="mri_aiAncillaryAnalysisDialogVisible = false">关闭</el-button>
      <el-button type="primary" @click="mri_aiAncillaryAnalysisDiagnosis()">🔄 重新分析</el-button>
    </template>
  </el-dialog>

  <!-- 编辑弹窗 -->
  <el-dialog v-model="showEditModal" title="✏️ 修改病历" width="65%" :close-on-click-modal="false" destroy-on-close>
    <div class="dialog-body">
      <div class="form-row">
        <div class="form-group flex-2">
          <label>病历概要</label>
          <el-input v-model="editForm.medrecAbstract" placeholder="简要描述病历" />
        </div>
        <div class="form-group flex-150">
          <label>病历状态</label>
          <el-select v-model="editForm.medrecState" style="width:100%">
            <el-option label="正常生效" value="0" />
            <el-option label="痊愈无效" value="1" />
            <el-option label="慢性病优先级降低" value="2" />
          </el-select>
        </div>
      </div>
      <div class="form-group">
        <label>病历详细内容（支持 Markdown）</label>
        <MarkdownEditorComponents v-model="editForm.medrecContent" />
      </div>
    </div>
    <template #footer>
      <el-button @click="showEditModal = false">取消</el-button>
      <el-button type="primary" @click="saveRecord" :loading="saving">保存修改</el-button>
    </template>
  </el-dialog>
</div>
</template>

<script>
import { getMedicalRecord, updateMedicalRecord, deleteMedicalRecord, getUserInfo, getCookie, llmInferenceGetStatus, llmInferenceSubmitTask } from '@/api/api.js'
import { errHandle, successHandle, msgHandle } from '@/utils/tools.js'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import MarkdownEditorComponents from '@/components/modules/MarkdownEditorComponents.vue'
import "@/assets/css/colorful_div.css"

export default {
  name: 'MedicalRecordInner',
  components: { MarkdownEditorComponents },
  data() {
    return {
      loading: true,
      medicalRecord: null,
      hasPermission: true,
      userType: 0,
      userRole: '',
      userId: null,
      canEdit: false,
      showEditModal: false,
      saving: false,
      editForm: { medrecAbstract: '', medrecState: '0', medrecContent: { html: '', md: '' } },
      mri_aiAncillaryAnalysisDialogVisible: false,
      mri_aiAncillaryAnalysisLoading: false,
      mri_aiAncillaryAnalysisResultRendered: '',
      mri_aiAncillaryAnalysisTitle: ''
    }
  },
  computed: {
    renderedContent() {
      if (!this.medicalRecord?.medrecContent) return ''
      return DOMPurify.sanitize(marked.parse(this.medicalRecord.medrecContent))
    }
  },
  mounted() { this.loadUserInfo() },
  methods: {
    async loadUserInfo() {
      try {
        this.userId = getCookie('userId') || ''
        const userRes = await getUserInfo(this.userId)
        if (userRes.data.code === 0) {
          const raw = userRes.data.userInfo.userType
          const num = parseInt(raw)
          this.userType = isNaN(num) ? (raw || 0) : num
          this.userRole = userRes.data.userInfo.role
          this.canEdit = this.userRole === 'doctor'
          await this.loadMedicalRecord()
        } else { errHandle('获取用户信息失败：' + userRes.data.msg); this.loading = false }
      } catch (error) { errHandle('加载用户信息时出错：' + error.message); this.loading = false }
    },
    async loadMedicalRecord() {
      try {
        const medrecId = this.$route.query.medrecId
        if (!medrecId) { errHandle('病历ID无效'); this.goBack(); return }
        const res = await getMedicalRecord(medrecId)
        if (res.data.code === 0) { this.medicalRecord = res.data.medicalRecord; this.hasPermission = true; this.canEdit = this.userRole === 'doctor' && !this.medicalRecord.medrecId.startsWith('MR-RPT-') }
        else if (res.data.code === 2) { this.hasPermission = false }
        else { errHandle('获取病历详情失败：' + res.data.msg) }
      } catch (error) { errHandle('加载病历详情时出错：' + error.message) }
      finally { this.loading = false }
    },
    editRecord() {
      this.editForm = {
        medrecAbstract: this.medicalRecord.medrecAbstract || '',
        medrecState: this.medicalRecord.medrecState,
        medrecContent: { html: '', md: this.medicalRecord.medrecContent || '' }
      }
      this.showEditModal = true
    },
    async deleteRecord() {
      try {
        const confirmed = await this.$confirm('确定要删除此病历吗？此操作不可恢复。', '确认删除', {
          confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning'
        }).catch(() => false)
        if (!confirmed) return
        const res = await deleteMedicalRecord(this.medicalRecord.medrecId)
        if (res.data.code === 0) { successHandle('病历已删除'); this.$router.push('/main/MedicalRecordOverview') }
        else { errHandle('删除失败：' + res.data.msg) }
      } catch (e) { errHandle('删除病历时出错：' + e.message) }
    },
    async saveRecord() {
      if (!this.editForm.medrecAbstract.trim()) { msgHandle('请输入病历概要'); return }
      if (!this.editForm.medrecContent.md.trim()) { msgHandle('请输入病历内容'); return }
      this.saving = true
      try {
        const res = await updateMedicalRecord(this.medicalRecord.medrecId, this.editForm.medrecAbstract, this.editForm.medrecState, this.editForm.medrecContent.md)
        if (res.data.code === 0) { successHandle('病历修改成功'); this.showEditModal = false; await this.loadMedicalRecord() }
        else { errHandle('修改病历失败：' + res.data.msg) }
      } catch (error) { errHandle('保存病历时出错：' + error.message) }
      finally { this.saving = false }
    },
    goBack() { this.$router.push('/main/MedicalRecordOverview') },
    getStateText(state) { const m = { '0': '正常生效', '1': '已痊愈', '2': '慢性管理' }; return m[state] || '未知' },
    formatTime(ts) {
      const d = new Date(parseInt(ts) * 1000)
      return d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
    },
    mri_aiAncillaryAnalysisDiagnosis() {
      this.mri_aiAncillaryAnalysisTitle = '🧠 智能诊断'
      this.mri_aiAncillaryAnalysisDialogVisible = true
      this.mri_aiAncillaryAnalysisLoading = true
      this.mri_aiAncillaryAnalysisResultRendered = ''
      const prompt = '辅助诊断任务。以下内容是患者的病历，请你深度挖掘病历信息，从医学专业角度和逻辑方面展开论述辅助分析病情，充分阐述理由并给出详细的治疗建议。\n病历内容：' + this.renderedContent
      this._runAI(prompt)
    },
    mri_aiAncillaryAnalysisRecommendations() {
      this.mri_aiAncillaryAnalysisTitle = '💊 药物推荐'
      this.mri_aiAncillaryAnalysisDialogVisible = true
      this.mri_aiAncillaryAnalysisLoading = true
      this.mri_aiAncillaryAnalysisResultRendered = ''
      const prompt = '医药推荐任务。以下内容是患者的病历，请你深度挖掘病历信息，从医学专业角度和逻辑方面，辅助医师给出详细的推荐药物清单和治疗建议。\n病历内容：' + this.renderedContent
      this._runAI(prompt)
    },
    _runAI(prompt) {
      llmInferenceSubmitTask([], prompt).then((res) => {
        if (res.data.code != 0) { errHandle('未成功发送数据：' + res.data.msg); this.mri_aiAncillaryAnalysisLoading = false; return }
        const task_id = res.data.taskId
        const timer = setInterval(() => {
          llmInferenceGetStatus(task_id).then((res2) => {
            if (res2.data.code != 0) { clearInterval(timer); errHandle('未成功获取响应：' + res2.data.msg); this.mri_aiAncillaryAnalysisLoading = false; return }
            if (res2.data.taskStatus == 0) {
              clearInterval(timer)
              this.mri_aiAncillaryAnalysisResultRendered = res2.data.taskResult
              this.mri_aiAncillaryAnalysisLoading = false
            }
          })
        }, 3500)
      }).catch((error) => { errHandle('AI分析执行失败：' + error); this.mri_aiAncillaryAnalysisLoading = false })
    }
  }
}
</script>

<style scoped>
/* === 全宽容器 === */
.mri-wrapper {
  width: 100%;
  min-height: 100vh;
  background: linear-gradient(160deg, #e8edf5 0%, #d5dce8 30%, #c8d6e5 60%, #e0e6f0 100%);
}
.mri-container {
  padding: 1.5rem 2rem 2.5rem;
  width: 100%;
  box-sizing: border-box;
}

/* === 空/无权限 === */
.mri-empty {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  padding: 5rem 2rem; background: #fff; border-radius: 14px;
  box-shadow: 0 2px 12px rgba(0,0,0,0.06); text-align: center;
}
.empty-icon-large { font-size: 4rem; margin-bottom: 1rem; }
.mri-empty h2 { margin: 0 0 0.5rem; color: #e74c3c; font-size: 1.4rem; }
.mri-empty p { margin: 0 0 1.5rem; color: #909399; }

/* === 顶部导航 === */
.mri-topbar {
  display: flex; align-items: center; justify-content: space-between;
  background: #fff; padding: 1rem 1.5rem; border-radius: 14px;
  box-shadow: 0 2px 12px rgba(0,0,0,0.06); margin-bottom: 1.25rem; flex-wrap: wrap; gap: 0.75rem;
}
.topbar-center { display: flex; align-items: center; gap: 0.75rem; flex-wrap: wrap; }
.topbar-title { margin: 0; font-size: 1.35rem; color: #2c3e50; font-weight: 700; }
.topbar-id { font-size: 0.8rem; color: #909399; font-family: 'Consolas', monospace; background: #f5f7fa; padding: 3px 10px; border-radius: 6px; }
.topbar-state { padding: 4px 14px; border-radius: 14px; font-size: 0.82rem; font-weight: 600; }
.badge-0 { background: #e1f3d8; color: #529b2e; }
.badge-1 { background: #d9ecff; color: #337ecc; }
.badge-2 { background: #fdf6ec; color: #b88230; }
.topbar-actions { display: flex; gap: 0.6rem; }

/* 按钮 */
.mri-btn-back {
  padding: 0.5rem 1.2rem; background: #f0f2f5; border: 1px solid #dcdfe6;
  color: #606266; border-radius: 8px; font-size: 0.9rem; cursor: pointer; transition: all 0.2s;
}
.mri-btn-back:hover { background: #e6e8eb; }
.mri-btn-edit {
  padding: 0.5rem 1.2rem; background: #409eff; border: none; color: #fff;
  border-radius: 8px; font-size: 0.9rem; cursor: pointer; font-weight: 500; transition: all 0.2s;
}
.mri-btn-edit:hover { background: #337ecc; transform: translateY(-1px); }
.mri-btn-delete {
  padding: 0.5rem 1.2rem; background: #f56c6c; border: none; color: #fff;
  border-radius: 8px; font-size: 0.9rem; cursor: pointer; font-weight: 500; transition: all 0.2s;
}
.mri-btn-delete:hover { background: #e04848; transform: translateY(-1px); }
.mri-btn-secondary {
  padding: 0.6rem 1.5rem; background: #f0f2f5; border: 1px solid #dcdfe6;
  color: #606266; border-radius: 8px; font-size: 0.95rem; cursor: pointer;
}

/* === 信息 + AI 双栏 === */
.mri-cards-row {
  display: flex; gap: 1.25rem; margin-bottom: 1.25rem; flex-wrap: wrap;
}

/* 信息卡片 */
.mri-info-card, .mri-ai-card, .mri-content-card {
  background: #fff; border-radius: 14px; box-shadow: 0 2px 12px rgba(0,0,0,0.06); padding: 1.5rem;
}
.mri-info-card { flex: 3; min-width: 380px; }
.mri-ai-card { flex: 2; min-width: 280px; }
.mri-content-card { margin-bottom: 2rem; }

.info-card-header, .ai-card-header, .content-card-header {
  display: flex; align-items: center; gap: 0.5rem; margin-bottom: 1.2rem;
  padding-bottom: 0.75rem; border-bottom: 2px solid #f0f2f5;
}
.info-card-icon { font-size: 1.4rem; }
.info-card-header h3, .ai-card-header h3, .content-card-header h3 {
  margin: 0; font-size: 1.15rem; color: #2c3e50; font-weight: 700;
}

/* 3 列信息网格 */
.info-grid-3 {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1rem;
}
.info-cell {
  display: flex; flex-direction: column; gap: 0.3rem;
  padding: 0.7rem 1rem; background: #fafbfc; border-radius: 8px;
  border: 1px solid #f0f2f5;
}
.info-cell.span-2 { grid-column: span 2; }
.info-label { font-size: 0.78rem; color: #909399; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
.info-value { font-size: 0.95rem; color: #303133; }
.info-value.highlight { font-size: 1.05rem; font-weight: 700; color: #409eff; }
.state-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 4px; }
.dot-0 { background: #67c23a; }
.dot-1 { background: #409eff; }
.dot-2 { background: #e6a23c; }

/* AI 卡片 */
.ai-desc { color: #909399; font-size: 0.9rem; margin: 0 0 1rem; line-height: 1.5; }
.ai-buttons { display: flex; flex-direction: column; gap: 0.75rem; }
.ai-btn {
  display: flex; align-items: center; gap: 1rem; padding: 1rem 1.2rem;
  border: 2px solid #ebeef5; border-radius: 12px; background: #fafbfc;
  cursor: pointer; transition: all 0.25s; text-align: left;
}
.ai-btn:hover { border-color: transparent; transform: translateY(-2px); }
.ai-btn.diagnosis:hover { background: linear-gradient(135deg, #ecf5ff, #d9ecff); box-shadow: 0 6px 20px rgba(64,158,255,0.2); }
.ai-btn.medication:hover { background: linear-gradient(135deg, #fef0f0, #fde2e2); box-shadow: 0 6px 20px rgba(245,108,108,0.2); }
.ai-btn-icon { font-size: 2rem; }
.ai-btn-text strong { display: block; font-size: 1rem; color: #2c3e50; margin-bottom: 2px; }
.ai-btn-text small { font-size: 0.8rem; color: #909399; }

/* 病历内容 */
.markdown-body {
  line-height: 1.8; color: #303133; font-size: 0.95rem;
  padding: 0.5rem 0;
}
.markdown-body :deep(h1), .markdown-body :deep(h2), .markdown-body :deep(h3) {
  color: #2c3e50; margin-top: 1.8em; margin-bottom: 0.6em; border-bottom: 1px solid #f0f2f5; padding-bottom: 0.3em;
}
.markdown-body :deep(h2) { font-size: 1.3rem; }
.markdown-body :deep(h3) { font-size: 1.1rem; }
.markdown-body :deep(p) { margin-bottom: 1em; }
.markdown-body :deep(ul), .markdown-body :deep(ol) { padding-left: 1.5em; margin-bottom: 1em; }
.markdown-body :deep(blockquote) {
  border-left: 4px solid #409eff; padding: 0.5em 1em; margin: 1em 0;
  background: #f5f7fa; border-radius: 0 8px 8px 0; color: #606266;
}
.markdown-body :deep(code) { background: #f5f7fa; padding: 2px 6px; border-radius: 4px; font-size: 0.88em; }
.markdown-body :deep(pre) { background: #2c3e50; color: #e8edf5; padding: 1.2rem; border-radius: 10px; overflow-x: auto; margin-bottom: 1em; }
.markdown-body :deep(table) { width: 100%; border-collapse: collapse; margin-bottom: 1em; }
.markdown-body :deep(th), .markdown-body :deep(td) { border: 1px solid #dcdfe6; padding: 0.6rem 1rem; text-align: left; }
.markdown-body :deep(th) { background: #f5f7fa; font-weight: 600; }

/* AI 结果 */
.ai-result-wrapper { padding: 0.5rem 0; }
.ai-disclaimer {
  background: #fdf6ec; border: 1px solid #faecd8; color: #b88230;
  padding: 0.8rem 1rem; border-radius: 8px; font-size: 0.88rem; margin-bottom: 1.2rem;
}
.ai-result-content { line-height: 1.8; color: #303133; }

/* 弹窗表单 */
.dialog-body { padding: 0.5rem 0; }
.form-row { display: flex; gap: 1rem; flex-wrap: wrap; margin-bottom: 0.5rem; }
.form-group { margin-bottom: 1.2rem; }
.form-group label { display: block; margin-bottom: 0.4rem; font-weight: 600; color: #303133; font-size: 0.9rem; }
.flex-2 { flex: 2; min-width: 200px; }
.flex-150 { width: 150px; flex-shrink: 0; }

@media (max-width: 768px) {
  .mri-container { padding: 1rem; }
  .mri-cards-row { flex-direction: column; }
  .mri-info-card, .mri-ai-card { min-width: auto; }
  .info-grid-3 { grid-template-columns: 1fr; }
  .info-cell.span-2 { grid-column: span 1; }
  .mri-topbar { flex-direction: column; align-items: stretch; }
}
</style>
