<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import { clinicalGet, clinicalPost, convertBlobToBase64, exportReportPDF, getCookie } from '@/api/api';

const router = useRouter();
const role = getCookie('role');
const isPatient = role === 'patient';
const profile = reactive({ full_name: '', sex: '', age: '', history: '' });
const form = reactive({ doctor_id: '', complaint: '', imageBase64: '', consentAccepted: false, cloudConsent: false });
const fileName = ref('');
const reading = ref(false);
const saving = ref(false);
const loading = ref(false);
const message = ref('');
const error = ref('');
const doctors = ref([]);
const requests = ref([]);
const reports = ref([]);
const patientLinks = ref([]);
const linkAccount = ref('');
const linkBusy = ref(false);
const historyPatient = ref('');
const comparison = ref([]);
const selectedReports = ref([]);
const requestLabels = {submitted: '待医生分析', draft: 'AI 分析已完成，等待医生确认发布', published: '报告已发布', cancelled: '已撤回'};
const historyPatients = computed(() => [...new Map(requests.value.map(r => [r.patient_id, r])).values()]);
const visibleComparison = computed(() => comparison.value.filter(r => selectedReports.value.includes(r.report_id + ':' + r.version)));

function fail(err) {
  error.value = err.response?.data?.detail || err.message || '操作未完成，请重试';
}
async function load() {
  loading.value = true;
  error.value = '';
  try {
    const calls = [clinicalGet('requests'), clinicalGet('patient-links')];
    if (isPatient) calls.push(clinicalGet('profile'), clinicalGet('doctors'), clinicalGet('published'));
    const results = await Promise.all(calls);
    requests.value = results[0].data.data;
    patientLinks.value = results[1].data.data;
    if (isPatient) {
      Object.assign(profile, results[2].data.data);
      doctors.value = results[3].data.data;
      reports.value = results[4].data.data;
    }
  } catch (err) { fail(err); }
  finally { loading.value = false; }
}
async function sendLinkRequest() {
  if (linkBusy.value || !linkAccount.value.trim()) return;
  linkBusy.value = true;
  error.value = '';
  try {
    const {data} = await clinicalPost('patient-links',{account:linkAccount.value.trim()});
    message.value = data.state === 'approved' ? '该患者已关联，可进入机器辅诊填写资料。' : '关联申请已发送，请患者在「我的检查」同意。';
    linkAccount.value = '';
    await load();
  } catch (err) { fail(err); }
  finally { linkBusy.value = false; }
}
async function decideLink(row, accepted) {
  if (linkBusy.value) return;
  linkBusy.value = true;
  try {
    await clinicalPost(`patient-links/${row.link_id}/decision`,{accepted});
    message.value = accepted ? '已同意，医师可以读取本人的健康档案并关联报告。' : '已拒绝关联申请。';
    await load();
  } catch (err) { fail(err); }
  finally { linkBusy.value = false; }
}
async function chooseImage(event) {
  const file = event.target.files?.[0];
  if (!file) return;
  if (file.size > 12 * 1024 * 1024) {
    error.value = '影像不能超过 12 MiB，原选择未更换';
    event.target.value = '';
    return;
  }
  reading.value = true;
  try { form.imageBase64 = await convertBlobToBase64(file); fileName.value = file.name; }
  catch (err) { fail(err); }
  finally { reading.value = false; event.target.value = ''; }
}
async function submitRequest() {
  if (saving.value || reading.value) return;
  saving.value = true;
  error.value = '';
  try {
    await clinicalPost('requests', form);
    Object.assign(form, {complaint: '', imageBase64: '', consentAccepted: false, cloudConsent: false});
    fileName.value = '';
    message.value = '资料已提交给所选医师，等待处理';
    await load();
  } catch (err) { fail(err); }
  finally { saving.value = false; }
}
async function revokeOrGrant(row) {
  try {
    await clinicalPost('requests/' + row.request_id + '/consent', {cloudConsent: !row.cloud_consent});
    await load();
  } catch (err) { fail(err); }
}
async function withdraw(row) {
  if (!window.confirm('撤回尚未处理的检查请求？提交的影像和主诉将被清除。')) return;
  try {
    await clinicalPost('requests/' + row.request_id + '/cancel');
    await load();
  } catch (err) { fail(err); }
}
function openRequest(row) {
  router.push({name: 'MultimodalDiagnosis', query: row.report_id ? {report: row.report_id} : {request: row.request_id}});
}
async function download(row) {
  try { await exportReportPDF(row.report_id, row.version); }
  catch (err) { fail(err); }
}
async function compareHistory() {
  comparison.value = [];
  selectedReports.value = [];
  if (!historyPatient.value) return;
  try {
    const result = await clinicalGet('published', {patient_id: historyPatient.value});
    comparison.value = result.data.data.filter(report => report.image_preview);
    const distinct = comparison.value.filter((report, index, rows) => rows.findIndex(row => row.report_id === report.report_id) === index);
    selectedReports.value = distinct.slice(0, 2).map(report => report.report_id + ':' + report.version);
  } catch (err) { fail(err); }
}
function timeLabel(epoch) { return new Date(epoch * 1000).toLocaleString('zh-CN'); }
onMounted(load);
</script>

<template>
  <main class="clinical-workspace">
    <header class="workspace-heading">
      <div><h1>{{ isPatient ? '我的检查' : '检查工作台' }}</h1>
        <p>{{ isPatient ? '提交资料、查看进度及医生已发布的报告。' : '处理患者提交的检查、发布报告及对比历史影像。' }}</p>
      </div>
      <button type="button" class="secondary" :disabled="loading" @click="load">刷新</button>
    </header>
    <p v-if="error" class="feedback error" role="alert">{{ error }}</p>
    <p v-if="message" class="feedback" role="status">{{ message }}</p>

    <section class="panel" aria-label="患者关联">
      <h2>{{ isPatient ? '医生关联申请' : '关联患者' }}</h2>
      <p class="muted">{{ isPatient ? '同意后，该医师可读取健康档案、提交本地筛查并向您发布报告。' : '输入患者的登录账号或患者编号，发送关联申请。患者同意后，可在机器辅诊一键填写档案。' }}</p>
      <form v-if="!isPatient" class="actions" @submit.prevent="sendLinkRequest">
        <input v-model="linkAccount" aria-label="患者登录账号" placeholder="患者登录账号或编号" maxlength="128" />
        <button class="primary" :disabled="linkBusy || !linkAccount.trim()">发送关联申请</button>
        <button type="button" class="secondary" @click="router.push({name:'MultimodalDiagnosis'})">前往机器辅诊</button>
      </form>
      <p v-if="!patientLinks.length" class="muted">暂无关联申请。</p>
      <div v-for="row in patientLinks" :key="row.link_id" class="request-row">
        <div><strong>{{ isPatient ? row.doctor_name : row.patient_username }}</strong>
          <p class="muted">{{ isPatient ? (row.hospital || '') : '' }} {{ {pending:'等待患者同意',approved:'已关联',declined:'已拒绝'}[row.state] }}</p>
        </div>
        <div v-if="isPatient && row.state === 'pending'" class="actions">
          <button class="primary" :disabled="linkBusy" @click="decideLink(row,true)">同意关联</button>
          <button class="secondary" :disabled="linkBusy" @click="decideLink(row,false)">拒绝</button>
        </div>
      </div>
    </section>

    <div v-if="isPatient" class="patient-grid">
      <section class="panel">
        <h2>健康档案</h2>
        <div class="fields">
          <p>姓名：{{ profile.full_name || '未填写' }}</p>
          <p>性别：{{ profile.sex || '未填写' }}　年龄：{{ profile.age || '未填写' }}</p>
          <p style="white-space: pre-wrap">既往病史、过敏史：{{ profile.history || '未填写' }}</p>
          <button class="secondary" type="button" @click="router.push({name:'AccountSetup',query:{from:'workspace'}})">编辑完整资料</button>
        </div>
      </section>
      <section class="panel">
        <h2>提交检查资料</h2>
        <form @submit.prevent="submitRequest" class="fields">
          <label>选择负责医师
            <select v-model="form.doctor_id" required><option value="">请选择已开通的医师</option>
              <option v-for="doctor in doctors" :key="doctor.user_id" :value="doctor.user_id">{{ doctor.user_name }} {{ doctor.hospital || '' }} {{ doctor.department || '' }}</option>
            </select>
          </label>
          <label>主诉 <textarea v-model="form.complaint" rows="3" maxlength="10000" placeholder="描述需要医师了解的症状与检查情况" /></label>
          <label>已有胸片（选填） <input type="file" accept=".jpg,.jpeg,.png,.bmp,.webp,.dcm,.dicom" :disabled="reading || saving" @change="chooseImage" /></label>
          <small v-if="fileName">{{ fileName }}</small>
          <label class="check"><input type="checkbox" v-model="form.consentAccepted" />同意将本次资料提供给所选医师</label>
          <label class="check"><input type="checkbox" v-model="form.cloudConsent" />允许对本次模型分数、定位结果及症状词进行云端分析（可撤回，原始胸片留在本地）</label>
          <button class="primary" :disabled="saving || reading || !form.doctor_id || !form.consentAccepted || (!form.complaint.trim() && !form.imageBase64)">提交给医生</button>
        </form>
      </section>
    </div>

    <section class="panel">
      <h2>{{ isPatient ? '检查进度' : '患者检查请求' }}</h2>
      <p v-if="!requests.length" class="muted">暂无检查请求。</p>
      <div v-for="row in requests" :key="row.request_id" class="request-row">
        <div><strong>{{ isPatient ? row.doctor_name : row.patient_name }}</strong>
          <p class="muted">{{ timeLabel(row.created_at) }} · {{ requestLabels[row.state] || row.state }}</p>
          <small>云端分析：{{ row.cloud_consent ? '患者允许' : '仅本地分析' }}</small>
        </div>
        <div class="actions" v-if="isPatient">
          <button v-if="row.state !== 'cancelled'" class="secondary" @click="revokeOrGrant(row)">{{ row.cloud_consent ? '改为仅本地分析' : '允许云端分析' }}</button>
          <button v-if="row.state === 'submitted'" class="secondary" @click="withdraw(row)">撤回请求</button>
        </div>
        <button v-else-if="row.state !== 'cancelled'" class="primary" @click="openRequest(row)">{{ row.state === 'submitted' ? '开始分析' : '打开报告' }}</button>
      </div>
    </section>
    <section v-if="isPatient" class="panel">
      <h2>我的正式报告</h2>
      <p v-if="!reports.length" class="muted">暂无医生已发布的报告。</p>
      <div v-for="row in reports" :key="row.report_id + ':' + row.version" class="request-row">
        <div><strong>{{ row.doctor_name }} · 第 {{ row.version }} 版</strong>
          <p>{{ row.conclusion }}</p><p class="muted">{{ row.published_at }} · {{ row.advice }}</p>
        </div>
        <button class="secondary" @click="download(row)">下载 PDF</button>
      </div>
    </section>
    <section v-else class="panel">
      <h2>历次影像对比</h2>
      <label>选择已有检查记录的患者
        <select v-model="historyPatient" @change="compareHistory">
          <option value="">请选择</option>
          <option v-for="row in historyPatients" :key="row.patient_id" :value="row.patient_id">{{ row.patient_name }}</option>
        </select>
      </label>
      <div v-if="comparison.length" class="comparison-select">
        <label v-for="row in comparison" :key="row.report_id + ':' + row.version" class="check">
          <input type="checkbox" v-model="selectedReports" :value="row.report_id + ':' + row.version"
            :disabled="selectedReports.length >= 2 && !selectedReports.includes(row.report_id + ':' + row.version)" />
          {{ row.published_at }} · 第 {{ row.version }} 版
        </label>
      </div>
      <p v-if="historyPatient && !comparison.length" class="muted">暂无可对比的已发布影像。</p>
      <div class="image-comparison">
        <article v-for="row in visibleComparison" :key="row.report_id + ':' + row.version">
          <h3>{{ row.published_at }}</h3><img :src="row.image_preview" alt="历史影像预览" />
          <p>模型分数：{{ row.resnet_score || '未分析' }}</p>
          <small>预处理：{{ row.model_versions?.preprocessing || '未记录' }}</small>
        </article>
      </div>
      <p class="muted">分数仅用于分别复核，不代表病情变化；不同模型或拍摄条件也可能导致差异。</p>
    </section>
  </main>
</template>

<style scoped>
.clinical-workspace { width:100%; min-width:0; box-sizing:border-box; padding:1.4rem; overflow:auto; background:#f4f7fa; color:#182d3b; }
.workspace-heading { display:flex; justify-content:space-between; align-items:center; gap:1rem; margin-bottom:1.2rem; }
h1 { margin:0 0 .3rem; font-size:1.7rem; } h2 { margin:0 0 1rem; font-size:1.15rem; }
.workspace-heading p,.muted { color:#586d7a; margin:.35rem 0; }
.patient-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,19rem),1fr)); gap:1rem; }
.panel { background:#fff; border:1px solid #dbe4eb; border-radius:10px; padding:1.1rem; margin-bottom:1rem; min-width:0; }
.fields { display:grid; gap:.85rem; } label:not(.check) { display:grid; gap:.35rem; font-weight:600; }
input:not([type=checkbox]),select,textarea { box-sizing:border-box; width:100%; padding:.55rem; font:inherit; border:1px solid #b9c8d3; border-radius:5px; background:#fff; color:#182d3b; }
.field-pair { display:grid; grid-template-columns:1fr 1fr; gap:.7rem; }.check { display:flex; align-items:flex-start; gap:.5rem; font-size:.9rem; font-weight:normal; }
button { padding:.6rem .85rem; border:1px solid transparent; border-radius:6px; font:inherit; cursor:pointer; white-space:nowrap; }
.primary { background:#166d91;color:white; }.secondary { background:#fff;color:#175b78;border-color:#b8cbd8; }button:disabled { opacity:.55;cursor:default; }
.request-row { display:flex; align-items:center; justify-content:space-between; gap:1rem; padding:.8rem 0; border-top:1px solid #e6ecf1; overflow-wrap:anywhere; }
.actions { display:flex; flex-wrap:wrap; gap:.5rem; }.feedback { padding:.6rem; background:#e5f4ea; }.error { background:#fcecea; color:#922; }
.comparison-select { display:flex; flex-wrap:wrap; gap:.7rem; margin:1rem 0; }.image-comparison { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr)); gap:1rem; }
.image-comparison img { width:100%; height:280px; object-fit:contain; background:#15202a; border-radius:6px; }.image-comparison h3 { font-size:.95rem; }
</style>
