<script setup>
import { computed, defineAsyncComponent, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ArrowRight, Bell, Plus, Refresh, Search, User } from '@element-plus/icons-vue';
import { clinicalGet, clinicalPost } from '@/api/api';

const ReportDialogs = defineAsyncComponent(() => import('./MultimodalDiagnosis.vue'));
const router = useRouter();
const route = useRoute();
const patients = ref([]);
const requests = ref([]);
const keyword = ref('');
const requestPatient = ref('');
const requestStatus = ref('all');
const activeView = ref(route.query.view === 'requests' ? 'requests' : 'patients');
const selectedKey = ref('');
const loading = ref(false);
const busy = ref(false);
const message = ref('');
const error = ref('');
const requestsSection = ref(null);
const patientDetail = ref(null);
const inviteOpen = ref(false);
const account = ref('');
const profile = ref(null);
const profileLoading = ref(false);
const profileError = ref('');
const comparison = ref(null);
const comparisonLoading = ref(false);
const comparisonLeft = ref('');
const comparisonRight = ref('');
const revoke = ref(null);
const reason = ref('');
const reportId = ref('');
let profileSequence = 0;

const linkLabels = {approved:'已关联', pending:'等待患者同意', declined:'已拒绝',
  revocation_pending:'等待管理员批准解除', revoked:'已解除', relink_pending:'等待患者重新同意'};
const requestLabels = {submitted:'待分析', draft:'待发布', published:'已发布', cancelled:'已撤回'};
const activePatients = computed(() => patients.value.filter(row => row.can_revoke || row.state === 'revocation_pending'));
const visiblePatients = computed(() => {
  const query = keyword.value.trim().toLowerCase();
  return patients.value.filter(row => [row.patient_name, row.patient_username, row.patient_id]
    .some(value => value?.toLowerCase().includes(query)));
});
const patientKey = row => row.link_id || row.patient_id;
const patientName = row => row.patient_name || row.patient_username || '患者';
const currentPatient = computed(() => visiblePatients.value.find(row => patientKey(row) === selectedKey.value) || visiblePatients.value[0]);
const visibleRequests = computed(() => requests.value.filter(row => (!requestPatient.value || row.patient_id === requestPatient.value)
  && (requestStatus.value === 'all' || row.state === requestStatus.value)));
const currentRequests = computed(() => currentPatient.value?.patient_id
  ? requests.value.filter(row => row.patient_id === currentPatient.value.patient_id) : []);
const pendingCount = computed(() => requests.value.filter(row => ['submitted', 'draft'].includes(row.state)).length);
const canOpenProfile = row => Boolean(row.patient_id && (row.can_revoke || row.state === 'revocation_pending'));
const timeLabel = epoch => epoch ? new Date(epoch * 1000).toLocaleString('zh-CN') : '';
const errorMessage = err => err.response?.data?.detail || '操作未完成，请重试。';
const selectedImages = computed(() => [comparisonLeft.value, comparisonRight.value]
  .map(id => comparison.value?.find(item => item.report_id === id)).filter(Boolean));

async function load() {
  if (loading.value) return;
  loading.value = true;
  error.value = '';
  try {
    const [links, checks] = await Promise.all([clinicalGet('patient-links'), clinicalGet('requests')]);
    patients.value = links.data.data;
    requests.value = checks.data.data;
  } catch (err) { error.value = errorMessage(err); }
  finally { loading.value = false; }
}

async function selectPatient(row) {
  selectedKey.value = patientKey(row);
  if (window.matchMedia('(max-width: 760px)').matches) {
    await nextTick();
    patientDetail.value?.scrollIntoView({block:'start'});
    patientDetail.value?.focus({preventScroll:true});
  }
}

async function showRequests(patientId = '', status = 'all') {
  requestPatient.value = patientId;
  requestStatus.value = status;
  activeView.value = 'requests';
  if (patientId) {
    await nextTick();
    requestsSection.value?.focus();
  }
}

async function loadProfile(patientId, available) {
  const sequence = ++profileSequence;
  profileLoading.value = Boolean(patientId && available);
  profile.value = null;
  profileError.value = '';
  comparison.value = null;
  comparisonLoading.value = false;
  if (!profileLoading.value) return;
  try {
    const {data} = await clinicalGet('patients/' + encodeURIComponent(patientId));
    if (sequence === profileSequence) profile.value = data.data;
  } catch (err) { if (sequence === profileSequence) profileError.value = errorMessage(err); }
  finally { if (sequence === profileSequence) profileLoading.value = false; }
}

async function compareImages() {
  if (!profile.value || comparisonLoading.value) return;
  const sequence = profileSequence;
  comparisonLoading.value = true;
  profileError.value = '';
  try {
    const {data} = await clinicalGet('published', {patient_id:profile.value.patient_id});
    if (sequence !== profileSequence) return;
    const reports = new Map();
    for (const item of data.data) if (item.image_preview && !reports.has(item.report_id)) reports.set(item.report_id, item);
    comparison.value = [...reports.values()];
    [comparisonLeft.value = '', comparisonRight.value = ''] = reports.keys();
  } catch (err) { if (sequence === profileSequence) profileError.value = errorMessage(err); }
  finally { if (sequence === profileSequence) comparisonLoading.value = false; }
}

async function sendInvite() {
  if (busy.value || !account.value.trim()) return;
  busy.value = true;
  error.value = message.value = '';
  try {
    const {data} = await clinicalPost('patient-links', {account:account.value.trim()});
    message.value = data.state === 'approved' ? '该患者已关联。' : data.state === 'revocation_pending'
      ? '该关联正在等待管理员批准解除。' : '关联申请已发送，患者可在「我的检查」中处理。';
    inviteOpen.value = false;
    account.value = '';
    await load();
  } catch (err) { error.value = errorMessage(err); }
  finally { busy.value = false; }
}

async function submitRevocation() {
  if (busy.value || !revoke.value || !reason.value.trim()) return;
  busy.value = true;
  error.value = message.value = '';
  try {
    await clinicalPost('patient-links/revoke', {patient_id:revoke.value.patient_id, reason:reason.value.trim()});
    message.value = '解除关联申请已提交，管理员批准后生效。';
    revoke.value = null;
    await load();
  } catch (err) { error.value = errorMessage(err); }
  finally { busy.value = false; }
}

const openRecords = patientId => router.push({name:'MedicalRecordOverview', query:{patient:patientId}});
function openRequest(row) {
  if (row.report_id) reportId.value = row.report_id;
  else router.push({name:'MultimodalDiagnosis', query:{request:row.request_id}});
}

watch([() => currentPatient.value?.patient_id, () => !!currentPatient.value && canOpenProfile(currentPatient.value)],
  ([id, available]) => loadProfile(id, available));
watch(() => route.query.view, value => { activeView.value = value === 'requests' ? 'requests' : 'patients'; });
onMounted(() => {
  window.addEventListener('focus', load);
  load();
});
onUnmounted(() => window.removeEventListener('focus', load));
</script>

<template>
  <main class="mmads-page patient-management">
    <header class="mmads-page-header">
      <div><h1>患者管理</h1><p>管理医患关联、患者档案与检查请求。</p></div>
      <div class="mmads-actions">
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        <el-button type="primary" :icon="Plus" @click="inviteOpen = true">发送关联申请</el-button>
      </div>
    </header>
    <div class="mmads-tabs" aria-label="患者管理视图">
      <button type="button" class="mmads-tab" :aria-pressed="activeView === 'patients'" @click="activeView = 'patients'">患者档案</button>
      <button type="button" class="mmads-tab" :aria-pressed="activeView === 'requests'" @click="showRequests()">
        检查请求 <span v-if="pendingCount" class="request-count" :title="pendingCount + ' 项待处理'">{{ pendingCount }}</span>
      </button>
    </div>
    <p v-if="message" role="status" class="notice">{{ message }}</p>
    <p v-if="error" role="alert" class="notice failure">{{ error }}</p>

    <div v-if="activeView === 'patients'" class="mmads-split">
      <section class="mmads-panel patient-list" aria-labelledby="patient-list-heading" v-loading="loading">
        <header class="list-heading">
          <div><h2 id="patient-list-heading"><el-icon><User /></el-icon> 患者</h2><span>{{ activePatients.length }} 位已关联</span></div>
          <el-input v-model="keyword" :prefix-icon="Search" clearable aria-label="搜索患者" placeholder="搜索患者姓名、账号或编号" />
        </header>
        <el-empty v-if="!loading && !visiblePatients.length" :image-size="66" :description="keyword ? '没有匹配的患者' : '暂无患者或关联申请'" />
        <div v-else class="mmads-list">
          <button v-for="row in visiblePatients" :key="patientKey(row)" type="button" class="mmads-item patient-card"
            :aria-pressed="patientKey(row) === (currentPatient && patientKey(currentPatient))" @click="selectPatient(row)">
            <span class="mmads-avatar" aria-hidden="true">{{ patientName(row).slice(0,1) }}</span>
            <span class="patient-label"><strong>{{ patientName(row) }}</strong>
              <small>{{ [row.sex, row.age, linkLabels[row.state]].filter(Boolean).join(' · ') }}</small>
            </span>
            <el-icon class="patient-arrow" aria-hidden="true"><ArrowRight /></el-icon>
          </button>
        </div>
      </section>

      <section v-if="currentPatient" ref="patientDetail" tabindex="-1" class="mmads-panel patient-detail" aria-label="患者信息介绍">
        <header class="detail-intro">
          <span class="mmads-avatar large" aria-hidden="true">{{ patientName(currentPatient).slice(0,1) }}</span>
          <div class="detail-identity"><h2>{{ patientName(currentPatient) }}</h2><p v-if="currentPatient.patient_username">{{ currentPatient.patient_username }}</p></div>
          <el-tag :type="currentPatient.state === 'approved' ? 'success' : 'info'">{{ linkLabels[currentPatient.state] || currentPatient.state }}</el-tag>
          <div v-if="canOpenProfile(currentPatient)" class="mmads-actions">
            <el-button @click="openRecords(currentPatient.patient_id)">查看病历本</el-button>
            <el-button v-if="currentPatient.state === 'approved'" type="primary"
              @click="router.push({name:'MultimodalDiagnosis',query:{patient:currentPatient.patient_id}})">新建检查</el-button>
          </div>
        </header>
        <div v-if="canOpenProfile(currentPatient)" class="detail-body" v-loading="profileLoading">
          <h3>患者信息</h3>
          <p v-if="profileError" role="alert" class="failure">{{ profileError }}</p>
          <dl v-if="profile" class="patient-facts">
            <div><dt>姓名</dt><dd>{{ profile.full_name }}</dd></div>
            <div><dt>性别</dt><dd>{{ profile.sex || '未填写' }}</dd></div>
            <div><dt>年龄</dt><dd>{{ profile.age || '未填写' }}</dd></div>
            <div><dt>最近检查</dt><dd>{{ timeLabel(currentPatient.last_checked_at) || '暂无记录' }}</dd></div>
            <div class="full-width"><dt>健康史</dt><dd>{{ profile.history || '未填写' }}</dd></div>
          </dl>
          <div class="mmads-actions profile-actions">
            <el-button :icon="Bell" @click="showRequests(currentPatient.patient_id)">检查请求{{ currentRequests.length ? '（' + currentRequests.length + '）' : '' }}</el-button>
            <el-button :loading="comparisonLoading" :disabled="!profile" @click="compareImages">查看历次影像</el-button>
            <el-button v-if="currentPatient.can_revoke" link type="danger" @click="revoke = currentPatient; reason = ''">申请解除关联</el-button>
          </div>
        <div v-if="comparison?.length" class="image-compare">
          <el-select v-model="comparisonLeft" aria-label="左侧影像">
            <el-option v-for="row in comparison" :key="row.report_id" :label="row.published_at" :value="row.report_id" :disabled="row.report_id === comparisonRight" />
          </el-select>
          <el-select v-if="comparison.length > 1" v-model="comparisonRight" aria-label="右侧影像">
            <el-option v-for="row in comparison" :key="row.report_id" :label="row.published_at" :value="row.report_id" :disabled="row.report_id === comparisonLeft" />
          </el-select>
          <figure v-for="row in selectedImages" :key="row.report_id">
            <img :src="row.image_preview" alt="历史胸片预览" /><figcaption>{{ row.published_at }} · {{ row.resnet_score || '无模型分数' }}</figcaption>
          </figure>
        </div>
        <p v-else-if="comparison" class="notice">暂无可对比的历史影像。</p>
        </div>
        <p v-else class="detail-body pending-info">{{ currentPatient.state === 'pending' || currentPatient.state === 'relink_pending'
          ? '患者同意申请后，即可查看档案并发起检查。' : '当前关联未生效。' }}</p>
      </section>
    </div>

    <section v-else ref="requestsSection" tabindex="-1" class="mmads-panel requests-panel" aria-labelledby="patient-requests-heading" v-loading="loading">
      <header class="requests-heading">
        <div><h2 id="patient-requests-heading">患者检查请求</h2><p>待处理 {{ pendingCount }} 项</p></div>
        <div class="mmads-actions">
          <el-select v-model="requestPatient" aria-label="按患者筛选检查请求" class="request-filter">
            <el-option label="全部患者" value="" />
            <el-option v-for="row in activePatients" :key="row.patient_id" :label="patientName(row)" :value="row.patient_id" />
          </el-select>
          <el-select v-model="requestStatus" aria-label="按状态筛选检查请求" class="request-filter">
            <el-option label="全部请求状态" value="all" />
            <el-option v-for="(label, status) in requestLabels" :key="status" :label="label" :value="status" />
          </el-select>
        </div>
      </header>
      <el-empty v-if="!loading && !visibleRequests.length" :image-size="72" description="暂无匹配的检查请求" />
      <article v-for="row in visibleRequests" :key="row.request_id" class="request-row">
        <div><strong>{{ row.patient_name }}</strong><p>{{ timeLabel(row.created_at) }} · {{ row.has_image ? '附胸片' : '文字资料' }}</p></div>
        <div class="mmads-actions"><el-tag :type="row.state === 'submitted' ? 'warning' : row.state === 'published' ? 'success' : 'info'">{{ requestLabels[row.state] || row.state }}</el-tag>
          <el-button v-if="row.state !== 'cancelled'" :type="row.state === 'submitted' ? 'primary' : 'default'"
            :disabled="row.relationship_revoked && !row.report_id" @click="openRequest(row)">{{ row.state === 'submitted' ? '开始分析' : '打开报告' }}</el-button>
        </div>
      </article>
    </section>

    <el-dialog v-model="inviteOpen" title="向患者发送关联申请" width="min(500px, 94vw)" append-to-body>
      <form @submit.prevent="sendInvite"><p>输入患者的登录账号或患者编号。</p>
        <el-input v-model="account" maxlength="128" aria-label="患者登录账号或编号" placeholder="患者登录账号或编号" />
        <p v-if="error" role="alert" class="failure">{{ error }}</p>
        <el-button class="dialog-submit" native-type="submit" type="primary" :loading="busy" :disabled="!account.trim()">发送申请</el-button>
      </form>
    </el-dialog>
    <el-dialog :model-value="!!revoke" title="申请解除患者关联" width="min(520px,94vw)" append-to-body @close="revoke = null">
      <p>管理员批准后生效，历史病历仍可查看。</p>
      <el-input v-model="reason" type="textarea" :rows="3" maxlength="500" aria-label="解除原因" placeholder="请输入解除原因" />
      <p v-if="error" role="alert" class="failure">{{ error }}</p>
      <template #footer><el-button @click="revoke = null">取消</el-button><el-button type="primary" :loading="busy" :disabled="!reason.trim()" @click="submitRevocation">提交审批</el-button></template>
    </el-dialog>
    <ReportDialogs v-if="reportId" :key="reportId" :embedded-report-id="reportId" @report-dismissed="reportId = ''" @report-updated="load" />
  </main>
</template>

<style scoped>
.patient-list { overflow:hidden; }
.list-heading { padding:12px; display:grid; gap:8px; }
.list-heading > div,.detail-intro,.request-row,.requests-heading { display:flex; align-items:center; gap:10px; }
.list-heading > div,.request-row,.requests-heading { justify-content:space-between; }
.patient-management h2,.patient-management h3 { margin:0; }
.list-heading h2 { display:flex; gap:6px; align-items:center; font-size:var(--mm-section); }
.list-heading span,.patient-label small,.detail-identity p,.requests-heading p,.request-row p { color:var(--mm-muted); font-size:var(--mm-meta); }
.patient-label { display:grid; gap:2px; min-width:0; }
.patient-label strong,.patient-label small { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.patient-arrow { margin-left:auto; color:var(--mm-muted); flex:none; }
.detail-intro { padding:15px 16px; flex-wrap:wrap; }
.detail-identity h2 { font-size:24px; line-height:1.25; overflow-wrap:anywhere; }
.detail-identity p,.requests-heading p,.request-row p { margin:2px 0 0; }
.detail-intro > .mmads-actions { margin-left:auto; }
.detail-body { border-top:1px solid var(--mm-border); padding:13px 16px 16px; color:var(--mm-ink); }
.detail-body h3 { font-size:var(--mm-section); }
.patient-facts { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); column-gap:12px; row-gap:10px; margin:10px 0; }
.patient-facts dt { color:var(--mm-muted); font-size:var(--mm-meta); }
.patient-facts dd { margin:2px 0 0; overflow-wrap:anywhere; white-space:pre-wrap; }
.full-width { grid-column:1 / -1; }
.profile-actions { margin-top:13px; }
.pending-info { margin:0; color:var(--mm-muted); }
.request-count { color:var(--mm-accent); background:var(--mm-accent-light); min-width:21px; padding:0 4px; text-align:center; border-radius:6px; font-size:var(--mm-meta); }
.requests-heading,.request-row { padding:12px 15px; flex-wrap:wrap; }
.requests-heading h2 { font-size:var(--mm-section); }
.request-row { border-top:1px solid var(--mm-border); }
.request-filter { width:160px; max-width:100%; }
.notice { margin:0 0 10px; padding:8px 11px; border-radius:7px; color:#1b674b; background:#e0f4eb; }
.failure { color:#a02b38; } .notice.failure { background:#ffeef0; }
.dialog-submit { margin-top:12px; }
.image-compare { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; margin-top:12px; }
.image-compare figure { margin:0; }
.image-compare img { width:100%; max-height:275px; object-fit:contain; border-radius:6px; background:#0f1723; }
.image-compare figcaption { color:var(--mm-muted); font-size:var(--mm-meta); }
@media (max-width:760px) { .detail-intro > .mmads-actions { margin-left:0; } }
</style>
