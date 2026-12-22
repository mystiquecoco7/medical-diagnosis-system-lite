<!-- 病历管理概览 - 全宽饱满设计 -->
<template>
<div class="mro-wrapper">
  <div class="mro-container">
    <!-- 顶部统计面板 -->
    <div class="mro-stats-bar">
      <div class="stat-card active">
        <div class="stat-icon">📋</div>
        <div class="stat-body">
          <div class="stat-value">{{ medicalRecords.length }}</div>
          <div class="stat-label">病历总数</div>
        </div>
      </div>
      <div class="stat-card normal">
        <div class="stat-icon">✅</div>
        <div class="stat-body">
          <div class="stat-value">{{ normalCount }}</div>
          <div class="stat-label">正常生效</div>
        </div>
      </div>
      <div class="stat-card recovered">
        <div class="stat-icon">🏥</div>
        <div class="stat-body">
          <div class="stat-value">{{ recoveredCount }}</div>
          <div class="stat-label">已痊愈</div>
        </div>
      </div>
      <div class="stat-card chronic">
        <div class="stat-icon">⚠️</div>
        <div class="stat-body">
          <div class="stat-value">{{ chronicCount }}</div>
          <div class="stat-label">慢性管理</div>
        </div>
      </div>
      <div class="stat-card doctor">
        <div class="stat-icon">👨‍⚕️</div>
        <div class="stat-body">
          <div class="stat-value">{{ uniqueDoctors }}</div>
          <div class="stat-label">涉及医师</div>
        </div>
      </div>
      <div class="stat-card patient">
        <div class="stat-icon">👤</div>
        <div class="stat-body">
          <div class="stat-value">{{ uniquePatients }}</div>
          <div class="stat-label">涉及患者</div>
        </div>
      </div>
    </div>

    <!-- 标题栏 -->
    <div class="mro-header">
      <div class="header-left">
        <h1 class="mro-title">📋 病历管理</h1>
        <span class="mro-subtitle">{{ userType === 1 ? '您负责的所有患者病历' : '您的个人病历记录' }}</span>
      </div>
      <div class="header-right">
        <el-input
          v-model="searchKeyword"
          placeholder="搜索病历概要、患者名、医师名..."
          :prefix-icon="Search"
          clearable
          class="mro-search"
          @input="filterRecords"
        />
        <button v-if="userType === 1" class="mro-btn-primary" @click="createRecord">
          <span>＋</span> 新建病历
        </button>
        <button class="mro-btn-secondary" @click="loadMedicalRecords">
          🔄 刷新
        </button>
      </div>
    </div>

    <!-- 加载中 -->
    <div class="mro-loading" v-if="loading">
      <el-icon class="mro-loading-icon" :size="48"><Loading /></el-icon>
      <span>正在加载病历数据...</span>
    </div>

    <!-- 空状态 -->
    <div class="mro-empty" v-else-if="filteredRecords.length === 0 && !searchKeyword">
      <div class="empty-icon-large">📭</div>
      <h2>暂无病历记录</h2>
      <p>{{ userType === 1 ? '点击「新建病历」创建第一份病历' : '您还没有任何病历记录，请咨询您的医生' }}</p>
      <button v-if="userType === 1" class="mro-btn-primary" @click="createRecord">＋ 创建第一份病历</button>
    </div>

    <!-- 搜索无结果 -->
    <div class="mro-empty" v-else-if="filteredRecords.length === 0 && searchKeyword">
      <div class="empty-icon-large">🔍</div>
      <h2>未找到匹配的病历</h2>
      <p>请尝试其他关键词</p>
    </div>

    <!-- 病历卡片网格 - 全宽自适应 -->
    <div class="mro-grid" v-else>
      <div
        class="mro-card"
        v-for="record in filteredRecords"
        :key="record.medrecId"
        @click="viewRecord(record.medrecId)"
      >
        <!-- 卡片顶部色带 -->
        <div class="card-accent" :class="'accent-' + record.medrecState"></div>

        <div class="card-main">
          <div class="card-top">
            <span class="card-id">#{{ record.medrecId.substring(0, 18) }}...</span>
            <span class="card-state" :class="'badge-' + record.medrecState">
              {{ getStateText(record.medrecState) }}
            </span>
          </div>

          <h3 class="card-title">{{ record.medrecAbstract || '（无概要）' }}</h3>

          <div class="card-meta">
            <div class="meta-item">
              <span class="meta-icon">👤</span>
              <span class="meta-text">{{ record.patientName }}</span>
              <span class="meta-tag">患者</span>
            </div>
            <div class="meta-item">
              <span class="meta-icon">👨‍⚕️</span>
              <span class="meta-text">{{ record.doctorName }}</span>
              <span class="meta-tag">医师</span>
            </div>
          </div>

          <div class="card-time">
            <div class="time-row">
              <span class="time-label">📅 创建</span>
              <span class="time-value">{{ formatTime(record.medrecCreateTime) }}</span>
            </div>
            <div class="time-row" v-if="record.medrecModifyTime !== record.medrecCreateTime">
              <span class="time-label">🕐 更新</span>
              <span class="time-value">{{ formatTime(record.medrecModifyTime) }}</span>
            </div>
          </div>
        </div>

        <div class="card-actions">
          <button class="card-btn view-btn" @click.stop="viewRecord(record.medrecId)">
            📖 查看详情
          </button>
          <button v-if="userType === 1 && !record.medrecId.startsWith('MR-RPT-')" class="card-btn delete-btn" @click.stop="deleteRecord(record.medrecId, $event)">
            🗑️ 删除
          </button>
        </div>
      </div>
    </div>

    <!-- 创建病历弹窗 -->
    <el-dialog v-model="showCreateModal" title="📝 创建新病历" width="65%" :close-on-click-modal="false" destroy-on-close>
      <div class="dialog-body">
        <div class="form-row">
          <div class="form-group flex-1">
            <label>所属患者 ID</label>
            <el-input v-model="createForm.medrecPatientId" placeholder="请输入患者用户ID" />
          </div>
          <div class="form-group flex-2">
            <label>病历概要</label>
            <el-input v-model="createForm.medrecAbstract" placeholder="简要描述病历内容" />
          </div>
          <div class="form-group flex-150">
            <label>病历状态</label>
            <el-select v-model="createForm.medrecState" style="width:100%">
              <el-option label="正常生效" value="0" />
              <el-option label="痊愈无效" value="1" />
              <el-option label="慢性病优先级降低" value="2" />
            </el-select>
          </div>
        </div>
        <div class="form-group">
          <label>病历详细内容（支持 Markdown）</label>
          <MarkdownEditorComponents v-model="createForm.medrecContent" />
        </div>
      </div>
      <template #footer>
        <el-button @click="showCreateModal = false">取消</el-button>
        <el-button type="primary" @click="saveRecord" :loading="saving">创建病历</el-button>
      </template>
    </el-dialog>
  </div>
</div>
</template>

<script>
import { getMedicalRecords, getUserInfo, getCookie, createMedicalRecord, deleteMedicalRecord } from '@/api/api.js'
import { errHandle, successHandle, msgHandle } from '@/utils/tools.js'
import MarkdownEditorComponents from '@/components/modules/MarkdownEditorComponents.vue'
import { Search, Loading } from '@element-plus/icons-vue'

export default {
  name: 'MedicalRecordOverview',
  components: { MarkdownEditorComponents, Search, Loading },
  data() {
    return {
      loading: true,
      medicalRecords: [],
      filteredRecords: [],
      searchKeyword: '',
      userType: 0,
      userId: null,
      showCreateModal: false,
      saving: false,
      createForm: {
        medrecPatientId: '',
        medrecAbstract: '',
        medrecState: '0',
        medrecContent: { html: '', md: '' }
      }
    }
  },
  computed: {
    normalCount() { return this.medicalRecords.filter(r => r.medrecState == '0').length },
    recoveredCount() { return this.medicalRecords.filter(r => r.medrecState == '1').length },
    chronicCount() { return this.medicalRecords.filter(r => r.medrecState == '2').length },
    uniqueDoctors() { return new Set(this.medicalRecords.map(r => r.doctorName).filter(Boolean)).size },
    uniquePatients() { return new Set(this.medicalRecords.map(r => r.patientName).filter(Boolean)).size }
  },
  mounted() { this.loadUserInfo() },
  methods: {
    filterRecords() {
      const kw = this.searchKeyword.toLowerCase().trim()
      if (!kw) { this.filteredRecords = [...this.medicalRecords]; return }
      this.filteredRecords = this.medicalRecords.filter(r =>
        (r.medrecAbstract || '').toLowerCase().includes(kw) ||
        (r.patientName || '').toLowerCase().includes(kw) ||
        (r.doctorName || '').toLowerCase().includes(kw) ||
        (r.medrecId || '').toLowerCase().includes(kw)
      )
    },
    async loadUserInfo() {
      try {
        this.userId = getCookie('userId') || ''
        const userRes = await getUserInfo(this.userId)
        if (userRes.data.code === 0) {
          this.userType = userRes.data.userInfo.role === 'doctor' ? 1 : 0
          await this.loadMedicalRecords()
        } else { errHandle('获取用户信息失败：' + userRes.data.msg); this.loading = false }
      } catch (error) { errHandle('加载用户信息时出错：' + error.message); this.loading = false }
    },
    async loadMedicalRecords() {
      try {
        const res = await getMedicalRecords()
        if (res.data.code === 0) {
          this.medicalRecords = res.data.medicalRecords
          this.filterRecords()
        } else { errHandle('获取病历列表失败：' + res.data.msg) }
      } catch (error) { errHandle('加载病历列表时出错：' + error.message) }
      finally { this.loading = false }
    },
    viewRecord(medrecId) { this.$router.push(`/main/MedicalRecordInner?medrecId=${medrecId}`) },
    async deleteRecord(medrecId, event) {
      event.stopPropagation()
      try {
        const confirmed = await this.$confirm('确定要删除此病历吗？此操作不可恢复。', '确认删除', {
          confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning'
        }).catch(() => false)
        if (!confirmed) return
        const res = await deleteMedicalRecord(medrecId)
        if (res.data.code === 0) { successHandle('病历已删除'); await this.loadMedicalRecords() }
        else { errHandle('删除失败：' + res.data.msg) }
      } catch (e) { errHandle('删除病历时出错：' + e.message) }
    },
    getStateText(state) {
      const m = { '0': '正常生效', '1': '已痊愈', '2': '慢性管理' }
      return m[state] || '未知'
    },
    formatTime(timestamp) {
      const date = new Date(parseInt(timestamp) * 1000)
      return date.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
    },
    createRecord() {
      this.createForm = { medrecPatientId: '', medrecAbstract: '', medrecState: '0', medrecContent: { html: '', md: '' } }
      this.showCreateModal = true
    },
    async saveRecord() {
      if (!this.createForm.medrecPatientId) { msgHandle('请输入患者ID'); return }
      if (!this.createForm.medrecAbstract.trim()) { msgHandle('请输入病历概要'); return }
      if (!this.createForm.medrecContent.md.trim()) { msgHandle('请输入病历内容'); return }
      this.saving = true
      try {
        const res = await createMedicalRecord(this.createForm.medrecPatientId, this.createForm.medrecAbstract, this.createForm.medrecState, this.createForm.medrecContent.md)
        if (res.data.code === 0) {
          successHandle('病历创建成功')
          this.showCreateModal = false
          await this.loadMedicalRecords()
          this.$router.push(`/main/MedicalRecordInner?medrecId=${res.data.medrecId}`)
        } else { errHandle('创建病历失败：' + res.data.msg) }
      } catch (error) { errHandle('创建病历时出错：' + error.message) }
      finally { this.saving = false }
    }
  }
}
</script>

<style scoped>
/* === 全宽容器 === */
.mro-wrapper {
  width: 100%;
  min-height: 100vh;
  background: linear-gradient(160deg, #e8edf5 0%, #d5dce8 30%, #c8d6e5 60%, #e0e6f0 100%);
}
.mro-container {
  padding: 1.5rem 2rem 2.5rem;
  width: 100%;
  box-sizing: border-box;
}

/* === 统计面板 === */
.mro-stats-bar {
  display: flex;
  gap: 1rem;
  margin-bottom: 1.5rem;
  flex-wrap: wrap;
}
.stat-card {
  flex: 1;
  min-width: 140px;
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 1rem 1.25rem;
  border-radius: 12px;
  background: #fff;
  box-shadow: 0 2px 12px rgba(0,0,0,0.06);
  border-left: 4px solid #409eff;
  transition: transform 0.2s, box-shadow 0.2s;
}
.stat-card:hover { transform: translateY(-2px); box-shadow: 0 6px 20px rgba(0,0,0,0.1); }
.stat-card.active { border-left-color: #409eff; }
.stat-card.normal { border-left-color: #67c23a; }
.stat-card.recovered { border-left-color: #409eff; }
.stat-card.chronic { border-left-color: #e6a23c; }
.stat-card.doctor { border-left-color: #9b59b6; }
.stat-card.patient { border-left-color: #1abc9c; }
.stat-icon { font-size: 2rem; }
.stat-body { flex: 1; }
.stat-value { font-size: 1.6rem; font-weight: 700; color: #2c3e50; line-height: 1.2; }
.stat-label { font-size: 0.85rem; color: #909399; margin-top: 2px; }

/* === 标题栏 === */
.mro-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 1rem;
  margin-bottom: 1.5rem;
  background: #fff;
  padding: 1.25rem 1.5rem;
  border-radius: 14px;
  box-shadow: 0 2px 12px rgba(0,0,0,0.06);
}
.header-left { display: flex; align-items: baseline; gap: 0.75rem; }
.mro-title { margin: 0; font-size: 1.5rem; color: #2c3e50; font-weight: 700; }
.mro-subtitle { color: #909399; font-size: 0.95rem; }
.header-right { display: flex; align-items: center; gap: 0.75rem; }
.mro-search { width: 280px; }

/* === 按钮 === */
.mro-btn-primary {
  display: flex; align-items: center; gap: 0.3rem;
  padding: 0.6rem 1.4rem;
  background: linear-gradient(135deg, #409eff, #337ecc);
  color: #fff; border: none; border-radius: 8px;
  font-size: 0.95rem; font-weight: 600; cursor: pointer;
  white-space: nowrap; transition: all 0.25s;
}
.mro-btn-primary:hover { transform: translateY(-2px); box-shadow: 0 6px 18px rgba(64,158,255,0.35); }
.mro-btn-secondary {
  display: flex; align-items: center; gap: 0.3rem;
  padding: 0.6rem 1.2rem;
  background: #f0f2f5; color: #606266; border: 1px solid #dcdfe6;
  border-radius: 8px; font-size: 0.9rem; cursor: pointer;
  white-space: nowrap; transition: all 0.25s;
}
.mro-btn-secondary:hover { background: #e6e8eb; }

/* === 加载/空状态 === */
.mro-loading, .mro-empty {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  padding: 5rem 2rem; background: #fff; border-radius: 14px;
  box-shadow: 0 2px 12px rgba(0,0,0,0.06); color: #909399;
}
.mro-loading-icon { animation: spin 1.2s linear infinite; margin-bottom: 1rem; color: #409eff; }
@keyframes spin { to { transform: rotate(360deg); } }
.empty-icon-large { font-size: 4rem; margin-bottom: 1rem; }
.mro-empty h2 { margin: 0 0 0.5rem; color: #2c3e50; font-size: 1.4rem; }
.mro-empty p { margin: 0 0 1.5rem; color: #909399; }

/* === 卡片网格 === */
.mro-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 1.25rem;
}

/* === 单张病历卡片 === */
.mro-card {
  display: flex; flex-direction: column;
  background: #fff; border-radius: 12px; overflow: hidden;
  box-shadow: 0 2px 12px rgba(0,0,0,0.06);
  cursor: pointer; transition: all 0.25s;
}
.mro-card:hover { transform: translateY(-4px); box-shadow: 0 10px 30px rgba(0,0,0,0.12); }
.card-accent { height: 4px; }
.accent-0 { background: linear-gradient(90deg, #67c23a, #85ce61); }
.accent-1 { background: linear-gradient(90deg, #409eff, #66b1ff); }
.accent-2 { background: linear-gradient(90deg, #e6a23c, #ebb563); }

.card-main { padding: 1.25rem 1.25rem 0.75rem; flex: 1; }
.card-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.6rem; }
.card-id { font-size: 0.8rem; color: #909399; font-family: 'Consolas', monospace; }
.card-state { padding: 3px 10px; border-radius: 12px; font-size: 0.78rem; font-weight: 600; }
.badge-0 { background: #e1f3d8; color: #529b2e; }
.badge-1 { background: #d9ecff; color: #337ecc; }
.badge-2 { background: #fdf6ec; color: #b88230; }

.card-title { margin: 0 0 0.8rem; font-size: 1.1rem; color: #2c3e50; font-weight: 600; line-height: 1.45; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }

.card-meta { display: flex; flex-wrap: wrap; gap: 1rem; margin-bottom: 0.7rem; }
.meta-item { display: flex; align-items: center; gap: 0.35rem; }
.meta-icon { font-size: 0.95rem; }
.meta-text { color: #606266; font-size: 0.9rem; font-weight: 500; }
.meta-tag { font-size: 0.7rem; padding: 1px 7px; border-radius: 4px; background: #f0f2f5; color: #909399; }

.card-time { border-top: 1px dashed #ebeef5; padding-top: 0.6rem; }
.time-row { display: flex; align-items: center; gap: 0.5rem; margin-bottom: 2px; font-size: 0.82rem; }
.time-label { color: #909399; }
.time-value { color: #606266; }

.card-actions { display: flex; gap: 0; border-top: 1px solid #f0f2f5; }
.card-btn { flex: 1; padding: 0.7rem 0; border: none; background: transparent; font-size: 0.88rem; cursor: pointer; transition: all 0.2s; font-weight: 500; display: flex; align-items: center; justify-content: center; gap: 0.3rem; }
.view-btn { color: #409eff; }
.view-btn:hover { background: #ecf5ff; }
.delete-btn { color: #f56c6c; border-left: 1px solid #f0f2f5; }
.delete-btn:hover { background: #fef0f0; }

/* === 弹窗 === */
.dialog-body { padding: 0.5rem 0; }
.form-row { display: flex; gap: 1rem; flex-wrap: wrap; }
.form-group { margin-bottom: 1.2rem; }
.form-group label { display: block; margin-bottom: 0.4rem; font-weight: 600; color: #303133; font-size: 0.9rem; }
.flex-1 { flex: 1; min-width: 160px; }
.flex-2 { flex: 2; min-width: 200px; }
.flex-150 { width: 150px; flex-shrink: 0; }

@media (max-width: 768px) {
  .mro-container { padding: 1rem; }
  .mro-stats-bar { gap: 0.6rem; }
  .stat-card { min-width: 100px; padding: 0.7rem; }
  .stat-value { font-size: 1.2rem; }
  .mro-grid { grid-template-columns: 1fr; }
  .mro-header { flex-direction: column; align-items: stretch; }
  .mro-search { width: 100%; }
}
</style>
