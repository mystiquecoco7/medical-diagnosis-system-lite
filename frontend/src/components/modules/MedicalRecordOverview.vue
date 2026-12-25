<script setup>
import { computed, defineAsyncComponent, nextTick, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { ArrowRight, Collection, Document, Plus, Refresh, Search } from '@element-plus/icons-vue';
import { createMedicalRecord, deleteMedicalRecord, getMedicalRecords, searchKnownPatients } from '@/api/api';
import MarkdownEditorComponents from './MarkdownEditorComponents.vue';

const ReportDialogs = defineAsyncComponent(() => import('./MultimodalDiagnosis.vue'));
const router = useRouter();
const route = useRoute();
const cases = ref([]);
const loading = ref(true);
const error = ref('');
const query = ref('');
const linkFilter = ref('all');
const activeBookKey = ref('');
const detailPanel = ref(null);
const openedReportId = ref('');
const openReportDetail = ref(false);
const highlightedCase = ref('');
const showCreate = ref(false);
const saving = ref(false);
const patients = ref([]);
const patientsLoading = ref(false);
const createForm = ref(emptyForm());
let patientSearchSequence = 0;

const stateLabels = {'0':'正常生效', '1':'已痊愈', '2':'慢性管理', draft:'待医师复核', temporary:'临时报告已出具', archive:'筛查存档'};
const selectedPatient = computed(() => typeof route.query.patient === 'string' ? route.query.patient : '');
const caseId = row => row.medrecId || row.reportId;
const dateLabel = (value, full = true) => value ? new Date(value * 1000).toLocaleString('zh-CN', full
  ? {year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit'}
  : {year:'numeric', month:'2-digit', day:'2-digit'}) : '时间未记录';
const caseBooks = computed(() => {
  const groups = new Map();
  const ordered = [...cases.value].sort((a,b) => (b.medrecCreateTime || 0) - (a.medrecCreateTime || 0)
    || caseId(b).localeCompare(caseId(a)));
  for (const row of ordered) {
    const key = row.patientId ? 'patient-' + row.patientId : 'temporary-' + caseId(row);
    if (!groups.has(key)) groups.set(key, {key, name:row.patientName, patientId:row.patientId, linked:row.linked, checks:[]});
    groups.get(key).checks.push(row);
  }
  return [...groups.values()];
});
const visibleBooks = computed(() => {
  const search = query.value.trim().toLowerCase();
  return caseBooks.value.filter(book => (!selectedPatient.value || selectedPatient.value === book.patientId)
    && (linkFilter.value === 'all' || book.linked === (linkFilter.value === 'linked'))
    && (!search || [book.name, book.patientId, ...book.checks.flatMap(row => [row.medrecAbstract, row.doctorName, caseId(row)])]
      .some(value => value?.toLowerCase().includes(search))));
});
const linkedCount = computed(() => caseBooks.value.filter(book => book.linked).length);
const activeBook = computed(() => visibleBooks.value.find(book => book.key === activeBookKey.value) || visibleBooks.value[0]);

function emptyForm(patientId = '') {
  return {medrecPatientId:patientId, medrecAbstract:'', medrecState:'0', medrecContent:{html:'',md:''}};
}

function focusCase(id, smooth = true) {
  const element = document.getElementById('case-' + id);
  if (!element) return;
  highlightedCase.value = id;
  element.scrollIntoView?.({behavior:smooth ? 'smooth' : 'auto', block:'start'});
  element.focus({preventScroll:true});
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const {data} = await getMedicalRecords({includeScreening:true});
    if (data.code !== 0) throw new Error(data.msg);
    cases.value = [...data.medicalRecords, ...(data.screeningReports || [])];
  } catch (err) {
    error.value = err.response?.data?.detail || err.message || '加载病历本失败。';
  } finally {
    loading.value = false;
  }
}

async function focusRequestedCase() {
  const id = route.query.case;
  if (typeof id !== 'string') return;
  const book = visibleBooks.value.find(item => item.checks.some(row => caseId(row) === id));
  if (book) activeBookKey.value = book.key;
  await nextTick();
  focusCase(id, false);
}

async function selectBook(book) {
  activeBookKey.value = book.key;
  highlightedCase.value = '';
  if (window.matchMedia('(max-width: 760px)').matches) {
    await nextTick();
    detailPanel.value?.scrollIntoView({block:'start'});
    detailPanel.value?.focus({preventScroll:true});
  }
}

async function refreshReport({reportId}) {
  await load();
  const book = visibleBooks.value.find(item => item.checks.some(row => row.reportId === reportId));
  if (book) activeBookKey.value = book.key;
}

function viewCase(row) {
  if (row.medrecId) router.push({name:'MedicalRecordInner', query:{medrecId:row.medrecId, patient:selectedPatient.value || undefined}});
  else openReport(row.reportId, true);
}

function openReport(reportId, detail = false) {
  openReportDetail.value = detail;
  openedReportId.value = reportId;
}

async function removeRecord(row) {
  try { await ElMessageBox.confirm('删除这次病历记录？', '删除病历', {type:'warning'}); }
  catch { return; }
  try {
    const {data} = await deleteMedicalRecord(row.medrecId);
    if (data.code !== 0) throw new Error(data.msg);
    await load();
    ElMessage.success('病历已删除');
  } catch (err) { ElMessage.error(err.response?.data?.detail || err.message); }
}

async function loadPatients(search) {
  const sequence = ++patientSearchSequence;
  patientsLoading.value = true;
  try {
    const {data} = await searchKnownPatients(search);
    if (sequence !== patientSearchSequence) return;
    if (data.code !== 0) throw new Error(data.msg);
    const selected = patients.value.find(row => row.patient_id === createForm.value.medrecPatientId);
    patients.value = data.data;
    if (selected && !patients.value.some(row => row.patient_id === selected.patient_id)) patients.value.unshift(selected);
  } catch (err) {
    if (sequence === patientSearchSequence) ElMessage.error(err.response?.data?.detail || err.message);
  } finally {
    if (sequence === patientSearchSequence) patientsLoading.value = false;
  }
}

async function startRecord() {
  const id = activeBook.value?.linked ? activeBook.value.patientId : selectedPatient.value;
  createForm.value = emptyForm();
  showCreate.value = true;
  await loadPatients(id);
  if (id && patients.value.some(row => row.patient_id === id)) createForm.value.medrecPatientId = id;
}

async function saveRecord() {
  const {medrecPatientId, medrecAbstract, medrecState, medrecContent} = createForm.value;
  if (!medrecPatientId || !medrecAbstract.trim() || !medrecContent.md.trim()) {
    ElMessage.warning('请选择患者，并填写病历概要和详细内容。');
    return;
  }
  saving.value = true;
  try {
    const {data} = await createMedicalRecord(medrecPatientId, medrecAbstract, medrecState, medrecContent.md);
    if (data.code !== 0) throw new Error(data.msg);
    showCreate.value = false;
    ElMessage.success('病历创建成功');
    router.push({name:'MedicalRecordInner',query:{medrecId:data.medrecId,patient:selectedPatient.value || undefined}});
  } catch (err) { ElMessage.error(err.response?.data?.detail || err.message); }
  finally { saving.value = false; }
}

watch(selectedPatient, () => { query.value = ''; linkFilter.value = 'all'; activeBookKey.value = ''; });
watch(() => route.query.case, focusRequestedCase);
onMounted(async () => { await load(); await focusRequestedCase(); });
</script>

<template>
  <main class="mmads-page records-page">
    <header class="mmads-page-header">
      <div><h1>病历管理</h1><p>按患者查看历次检查与诊疗记录。</p></div>
      <div class="mmads-actions">
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        <el-button type="primary" :icon="Plus" @click="startRecord">新建病历</el-button>
      </div>
    </header>
    <section class="mmads-panel record-toolbar" aria-label="病历筛选">
      <div class="mmads-actions filters">
        <el-input v-model="query" :prefix-icon="Search" clearable aria-label="搜索病例" placeholder="搜索患者、概要或编号" />
        <el-select v-model="linkFilter" aria-label="是否关联" class="link-filter">
          <el-option value="all" label="全部关联状态" /><el-option value="linked" label="已关联" /><el-option value="unlinked" label="未关联" />
        </el-select>
        <el-button v-if="selectedPatient" plain @click="router.push({name:'MedicalRecordOverview'})">查看全部患者</el-button>
      </div>
      <dl class="record-metrics" aria-label="病历统计">
        <div><dt>病历本</dt><dd>{{ caseBooks.length }}</dd></div>
        <div><dt>记录</dt><dd>{{ cases.length }}</dd></div>
        <div><dt>已关联</dt><dd>{{ linkedCount }}</dd></div>
      </dl>
    </section>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <p v-if="openedReportId" role="status" class="mmads-sr-only">正在打开筛查证据</p>
    <div class="mmads-split records-split" v-loading="loading">
      <section class="mmads-panel book-list" aria-labelledby="case-books-heading">
        <header class="book-list-heading"><h2 id="case-books-heading"><el-icon><Collection /></el-icon> 患者病历本</h2><span>{{ visibleBooks.length }} 本</span></header>
        <el-empty v-if="!loading && !visibleBooks.length" :image-size="66" :description="selectedPatient && !caseBooks.some(book => book.patientId === selectedPatient) ? '该患者暂无病历' : '暂无匹配的病历'" />
        <div v-else class="mmads-list">
          <button v-for="book in visibleBooks" :key="book.key" type="button" class="mmads-item book-item"
            :aria-pressed="book.key === activeBook?.key" @click="selectBook(book)">
            <span class="mmads-avatar" aria-hidden="true">{{ book.name.slice(0,1) }}</span>
            <span class="book-item-text"><strong>{{ book.name }}</strong><small>{{ book.checks.length }} 次记录 · {{ book.patientId ? dateLabel(book.checks[0].medrecCreateTime, false) : '临时就诊' }}</small></span>
            <el-icon class="book-arrow" aria-hidden="true"><ArrowRight /></el-icon>
          </button>
        </div>
      </section>
      <section v-if="activeBook" ref="detailPanel" class="mmads-panel case-book" tabindex="-1" aria-label="当前患者的检查记录">
        <header class="book-header">
          <span class="mmads-avatar large" aria-hidden="true">{{ activeBook.name.slice(0,1) }}</span>
          <div><h2>{{ activeBook.name }}</h2><span>{{ activeBook.checks.length }} 次记录 · {{ activeBook.patientId ? '最近 ' + dateLabel(activeBook.checks[0].medrecCreateTime, false) : '临时就诊' }}</span></div>
          <el-tag class="book-state" :type="activeBook.linked ? 'success' : 'info'">{{ activeBook.linked ? '已关联' : '未关联' }}</el-tag>
        </header>
        <div class="book-content">
          <h3 class="timeline-heading"><el-icon><Document /></el-icon> 历次检查</h3>
          <nav v-if="activeBook.checks.length > 1" class="timeline" aria-label="检查时间线">
            <button v-for="row in activeBook.checks" :key="caseId(row)" type="button"
              :aria-current="highlightedCase === caseId(row) ? 'location' : undefined" @click="focusCase(caseId(row))">{{ dateLabel(row.medrecCreateTime) }}</button>
          </nav>
          <article v-for="row in activeBook.checks" :key="caseId(row)" :id="'case-' + caseId(row)" tabindex="-1"
            :class="['check-card',{highlighted:highlightedCase === caseId(row)}]">
            <div class="check-time"><time>{{ dateLabel(row.medrecCreateTime) }}</time><el-tag size="small" type="info">{{ stateLabels[row.medrecState] || '病历记录' }}</el-tag></div>
            <h3>{{ row.medrecAbstract || (row.medrecId ? '未填写概要' : '胸片与主诉筛查') }}</h3>
            <p>{{ row.doctorName }}</p>
            <div class="mmads-actions">
              <el-button :type="row.medrecId ? 'primary' : 'default'" @click="viewCase(row)">查看病例详情</el-button>
              <el-button v-if="row.reportId" :type="row.medrecId ? 'default' : 'primary'" :loading="openedReportId === row.reportId && !openReportDetail" @click="openReport(row.reportId)">打开筛查证据</el-button>
              <el-button v-if="row.medrecId && !row.reportId && !row.medrecId.startsWith('MR-RPT-')" link type="danger" @click="removeRecord(row)">删除病历</el-button>
            </div>
          </article>
        </div>
      </section>
    </div>

    <el-dialog v-model="showCreate" title="创建病历" width="min(900px, 95vw)" :close-on-click-modal="false" destroy-on-close append-to-body>
      <div class="create-fields">
        <label>所属患者
          <el-select v-model="createForm.medrecPatientId" filterable remote clearable :remote-method="loadPatients"
            :loading="patientsLoading" placeholder="搜索已关联患者的姓名或账号" aria-label="所属患者">
            <el-option v-for="patient in patients" :key="patient.patient_id" :label="patient.full_name + '（' + patient.username + '）'" :value="patient.patient_id" />
          </el-select>
        </label>
        <label>病历概要<el-input v-model="createForm.medrecAbstract" /></label>
        <label>病历状态<el-select v-model="createForm.medrecState">
          <el-option label="正常生效" value="0" /><el-option label="已痊愈" value="1" /><el-option label="慢性管理" value="2" />
        </el-select></label>
      </div>
      <el-button link type="primary" @click="router.push({name:'PatientManagement'})">前往患者管理发送关联申请</el-button>
      <p>病历详细内容</p><MarkdownEditorComponents v-model="createForm.medrecContent" />
      <template #footer><el-button @click="showCreate = false">取消</el-button><el-button type="primary" :loading="saving" @click="saveRecord">创建病历</el-button></template>
    </el-dialog>

    <ReportDialogs v-if="openedReportId" :key="openedReportId" :embedded-report-id="openedReportId" :start-with-report-detail="openReportDetail"
      @report-dismissed="openedReportId = ''" @report-updated="refreshReport" />
  </main>
</template>

<style scoped>
.records-page { padding-bottom:24px; }
.record-toolbar,.book-list-heading,.book-header,.check-time { display:flex; align-items:center; gap:10px; }
.record-toolbar { justify-content:space-between; flex-wrap:wrap; margin-bottom:16px; padding:12px 14px; }
.filters { flex:1 1 450px; min-width:0; }
.filters > :deep(.el-input) { flex:1 1 185px; min-width:min(100%,175px); max-width:290px; }
.link-filter { width:168px; max-width:100%; }
.record-metrics { display:flex; gap:14px; margin:0; color:var(--mm-muted); white-space:nowrap; }
.record-metrics div { display:flex; gap:5px; align-items:center; }
.record-metrics dt { font-size:var(--mm-meta); }
.record-metrics dd { margin:0; color:var(--mm-ink); font-size:18px; font-weight:700; font-variant-numeric:tabular-nums; }
.book-list { overflow:hidden; }
.book-list-heading { min-height:50px; padding:4px 14px; justify-content:space-between; }
.book-list-heading h2,.timeline-heading { display:flex; gap:6px; align-items:center; margin:0; font-size:var(--mm-section); }
.book-list-heading span { color:var(--mm-muted); font-size:var(--mm-meta); }
.book-item-text { min-width:0; display:grid; gap:2px; }
.book-item-text strong,.book-item-text small { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.book-item-text small,.book-header div > span,.check-card p { color:var(--mm-muted); font-size:var(--mm-meta); }
.book-arrow { flex:none; margin-left:auto; color:var(--mm-muted); }
.book-header { padding:15px 17px; flex-wrap:wrap; }
.book-header h2 { font-size:24px; line-height:1.25; margin:0; overflow-wrap:anywhere; }
.book-header .book-state { margin-left:auto; }
.book-state.el-tag--success { --el-tag-text-color:#226347; --el-tag-bg-color:#e8f4ee; --el-tag-border-color:#cfe7d9; }
.book-content { border-top:1px solid var(--mm-border); padding:13px 16px 15px; }
.timeline-heading { margin-bottom:9px; }
.timeline { display:flex; gap:6px; overflow:auto; padding-bottom:7px; margin-bottom:6px; scrollbar-width:thin; }
.timeline button { flex:none; color:#315383; background:#f5f7fc; border:1px solid #dce6f2; border-radius:6px; padding:7px 9px; cursor:pointer; font:inherit; font-size:var(--mm-meta); }
.timeline button[aria-current] { color:#fff; background:var(--mm-accent); border-color:var(--mm-accent); }
.check-card { position:relative; scroll-margin-top:12px; margin-left:4px; border-left:2px solid #dce6f1; padding:9px 12px 13px; overflow-wrap:anywhere; }
.check-card::before { content:''; position:absolute; left:-5px; top:16px; width:8px; height:8px; border-radius:50%; background:#7191bf; }
.check-card.highlighted { border-color:var(--mm-accent); background:var(--mm-accent-light); border-radius:0 8px 8px 0; }
.check-time { flex-wrap:wrap; }
.check-time time { font-size:var(--mm-meta); color:var(--mm-muted); font-variant-numeric:tabular-nums; }
.check-time :deep(.el-tag) { --el-tag-text-color:#425b7e; --el-tag-bg-color:#f0f4fa; --el-tag-border-color:#dce6f3; }
.check-card h3 { font-size:18px; margin:5px 0 0; }
.check-card p { margin:2px 0 0; }
.check-card .mmads-actions { margin-top:8px; }
.create-fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,185px),1fr)); gap:.85rem; }
.create-fields label { display:grid; gap:.35rem; }
.error { color:#a32e41; margin:0 0 10px; }
@media (max-width:760px) { .book-header,.book-content { padding-inline:12px; } .record-toolbar { align-items:flex-start; } }
</style>
