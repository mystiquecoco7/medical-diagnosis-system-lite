<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Delete, Document, FolderOpened, Refresh, Upload } from '@element-plus/icons-vue';
import { clinicalGet, clinicalPost, convertBlobToBase64 } from '@/api/api';

const router = useRouter();
const profile = reactive({ full_name: '', sex: '', age: '', history: '' });
const form = reactive({ doctor_id: '', complaint: '', imageBase64: '', consentAccepted: false });
const fileInput = ref(null);
const fileName = ref('');
const imageError = ref('');
const reading = ref(false);
const saving = ref(false);
const loading = ref(false);
const message = ref('');
const error = ref('');
const doctors = ref([]);
const requests = ref([]);
const patientLinks = ref([]);
const linkBusy = ref(false);
const requestLabels = {submitted: '待医生分析', draft: '待医生确认发布', published: '报告已发布', cancelled: '已撤回'};
const linkLabels = {pending:'等待同意', approved:'已关联', declined:'已拒绝', revocation_pending:'解除关联待审批', revoked:'已解除', relink_pending:'等待重新同意'};
const canSubmit = computed(() => !saving.value && !reading.value && Boolean(form.doctor_id && form.consentAccepted && (form.complaint.trim() || form.imageBase64)));
function fail(err) {
  error.value = err.response?.data?.detail || err.message || '操作未完成，请重试';
}
async function load() {
  loading.value = true;
  error.value = '';
  try {
    const [checks, links, health, clinicians] = await Promise.all([
      clinicalGet('requests'), clinicalGet('patient-links'), clinicalGet('profile'), clinicalGet('doctors'),
    ]);
    requests.value = checks.data.data;
    patientLinks.value = links.data.data;
    Object.assign(profile, health.data.data);
    doctors.value = clinicians.data.data;
  } catch (err) { fail(err); }
  finally { loading.value = false; }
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
  const input = event.currentTarget;
  const file = input.files?.[0];
  input.value = '';
  if (!file || saving.value || reading.value) return;
  imageError.value = '';
  if (file.size > 12 * 1024 * 1024) {
    imageError.value = '胸片文件不能超过 12 MiB。';
    return;
  }
  reading.value = true;
  try {
    form.imageBase64 = await convertBlobToBase64(file);
    fileName.value = file.name;
  } catch { imageError.value = '读取胸片失败，请重新选择文件。'; }
  finally { reading.value = false; }
}

function clearImage() {
  form.imageBase64 = '';
  fileName.value = '';
  imageError.value = '';
  if (fileInput.value) fileInput.value.value = '';
}

async function submitRequest() {
  if (!canSubmit.value) return;
  saving.value = true;
  error.value = '';
  try {
    await clinicalPost('requests', {...form});
    Object.assign(form, {complaint: '', consentAccepted: false});
    clearImage();
    message.value = '资料已提交给所选医师，等待处理';
    await load();
  } catch (err) { fail(err); }
  finally { saving.value = false; }
}
async function withdraw(row) {
  if (!window.confirm('撤回尚未处理的检查请求？提交的影像和主诉将被清除。')) return;
  try {
    await clinicalPost('requests/' + row.request_id + '/cancel');
    await load();
  } catch (err) { fail(err); }
}
function timeLabel(epoch) { return new Date(epoch * 1000).toLocaleString('zh-CN'); }
onMounted(load);
</script>

<template>
  <main class="mmads-page patient-checks">
    <header class="mmads-page-header">
      <div><h1>我的检查</h1><p>提交检查资料并查看医生处理进度。</p></div>
      <div class="mmads-actions">
        <el-button :icon="FolderOpened" @click="router.push({name:'PatientHistory'})">历次病历查询</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
      </div>
    </header>
    <p v-if="error" class="feedback error" role="alert">{{ error }}</p>
    <p v-if="message" class="feedback" role="status">{{ message }}</p>

    <div class="checks-layout">
      <section class="mmads-panel checks-panel" aria-labelledby="submission-heading">
        <h2 id="submission-heading">提交检查资料</h2>
        <form class="check-form" @submit.prevent="submitRequest">
          <label for="check-doctor">负责医师</label>
          <select id="check-doctor" v-model="form.doctor_id" required :disabled="saving">
            <option value="">请选择已开通的医师</option>
            <option v-for="doctor in doctors" :key="doctor.user_id" :value="doctor.user_id">{{ doctor.user_name }} {{ doctor.hospital || '' }} {{ doctor.department || '' }}</option>
          </select>

          <label for="check-complaint">主诉</label>
          <textarea id="check-complaint" v-model="form.complaint" rows="4" maxlength="10000" :disabled="saving"
            placeholder="填写主要症状、持续时间或已有的检查情况" />

          <fieldset class="chest-field">
            <legend>已有胸片 <small>选填</small></legend>
            <div class="file-area" :aria-busy="reading">
              <input ref="fileInput" type="file" hidden accept=".jpg,.jpeg,.png,.bmp,.webp,.dcm,.dicom" @change="chooseImage" />
              <div v-if="fileName" class="selected-file" role="status">
                <span class="file-icon" aria-hidden="true"><el-icon><Document /></el-icon></span>
                <div><strong>{{ fileName }}</strong><small>已选胸片</small></div>
              </div>
              <div class="mmads-actions file-actions">
                <el-button class="file-picker" native-type="button" :icon="Upload" :loading="reading" :disabled="saving || reading"
                  aria-describedby="check-file-formats" @click="fileInput?.click()">{{ fileName ? '更换胸片' : '选择胸片' }}</el-button>
                <el-button v-if="fileName" class="file-remove" native-type="button" :icon="Delete"
                  :disabled="saving || reading" @click="clearImage">移除文件</el-button>
              </div>
              <small id="check-file-formats">支持 JPG、PNG、WebP、BMP、DICOM，最大 12 MiB</small>
              <p v-if="imageError" class="file-error" role="alert">{{ imageError }}</p>
            </div>
          </fieldset>

          <label class="check-consent">
            <input v-model="form.consentAccepted" type="checkbox" :disabled="saving" />
            <span>同意将本次资料提供给所选医师，由医师按需发起辅助会诊。</span>
          </label>
          <small class="data-note">辅助会诊使用结构化线索，原始胸片保留在本机。</small>
          <div class="mmads-actions submit-actions">
            <el-button type="primary" native-type="submit" :loading="saving" :disabled="!canSubmit">提交给医生</el-button>
          </div>
        </form>
      </section>

      <div class="checks-sidebar">
        <section class="mmads-panel checks-panel" aria-labelledby="progress-heading">
          <h2 id="progress-heading">检查进度</h2>
          <p v-if="!requests.length" class="muted">暂无检查请求。</p>
          <article v-for="row in requests" :key="row.request_id" class="check-row">
            <div class="check-row-body">
              <h3>{{ row.doctor_name }}</h3>
              <p class="muted">{{ timeLabel(row.created_at) }}</p>
              <small v-if="row.relationship_revoked">关联已解除，重新关联后可继续提交检查。</small>
            </div>
            <el-tag :type="row.state === 'published' ? 'success' : row.state === 'submitted' ? 'warning' : 'info'">
              {{ requestLabels[row.state] || row.state }}
            </el-tag>
            <div v-if="row.state === 'submitted' || row.state === 'published'" class="mmads-actions row-actions">
              <el-button v-if="row.state === 'submitted'" plain @click="withdraw(row)">撤回请求</el-button>
              <el-button v-if="row.state === 'published'" type="primary" plain @click="router.push({name:'PatientHistory',query:{report:row.report_id}})">查看本次病历</el-button>
            </div>
          </article>
        </section>

        <section class="mmads-panel checks-panel" aria-labelledby="link-heading">
          <h2 id="link-heading">医生关联申请</h2>
          <p v-if="!patientLinks.length" class="muted">暂无关联申请。</p>
          <p v-else-if="patientLinks.some(row => ['pending','relink_pending'].includes(row.state))" class="muted">
            同意后，该医师可读取健康档案、提交筛查并向您发布报告。
          </p>
          <article v-for="row in patientLinks" :key="row.link_id" class="check-row">
            <div class="check-row-body"><h3>{{ row.doctor_name }}</h3><p v-if="row.hospital" class="muted">{{ row.hospital }}</p></div>
            <el-tag :type="row.state === 'approved' ? 'success' : 'info'">{{ linkLabels[row.state] || row.state }}</el-tag>
            <div v-if="['pending','relink_pending'].includes(row.state)" class="mmads-actions row-actions">
              <el-button type="primary" :disabled="linkBusy" @click="decideLink(row,true)">同意关联</el-button>
              <el-button :disabled="linkBusy" @click="decideLink(row,false)">拒绝</el-button>
            </div>
          </article>
        </section>

        <section class="mmads-panel checks-panel" aria-labelledby="health-heading">
          <h2 id="health-heading">健康档案</h2>
          <dl class="health-summary">
            <dt>姓名</dt><dd>{{ profile.full_name || '未填写' }}</dd>
            <dt>性别与年龄</dt><dd>{{ profile.sex || '未填写' }} · {{ profile.age || '未填写' }}</dd>
            <dt>既往病史、过敏史</dt><dd>{{ profile.history || '未填写' }}</dd>
          </dl>
          <div class="mmads-actions"><el-button @click="router.push({name:'AccountSetup',query:{from:'checks'}})">编辑完整资料</el-button></div>
        </section>
      </div>
    </div>
  </main>
</template>

<style scoped>
.checks-layout { display:grid; grid-template-columns:minmax(0,1.45fr) minmax(0,1fr); align-items:start; gap:var(--mm-gap,16px); }
.checks-sidebar { display:grid; min-width:0; gap:var(--mm-gap,16px); }
.checks-panel { padding:clamp(14px,1.5vw,22px); }
.checks-panel h2 { margin:0 0 12px; font-size:var(--mm-section,19px); line-height:1.3; }
.checks-panel h3 { margin:0; font-size:var(--mm-body,16px); font-weight:650; }
.check-form { display:grid; }
.check-form > label,.chest-field legend { margin-bottom:6px; font-weight:650; }
.check-form select,.check-form textarea { box-sizing:border-box; width:100%; padding:9px 11px; margin-bottom:17px; font:inherit; border:1px solid var(--mm-border,#c6dfcf); border-radius:7px; background:#fff; color:inherit; }
.check-form select { min-height:42px; }
.check-form textarea { resize:vertical; }
.check-form select:focus-visible,.check-form textarea:focus-visible { outline:2px solid var(--mm-accent,#286d50); outline-offset:1px; }
.chest-field { min-width:0; border:0; margin:0 0 17px; }
.chest-field legend small { margin-left:4px; font-weight:400; }
.file-area { display:grid; gap:9px; min-width:0; border:1px dashed var(--mm-border,#c6dfcf); border-radius:9px; padding:12px; background:var(--mm-accent-light,#eaf6ee); }
.selected-file { display:flex; align-items:center; gap:10px; min-width:0; }
.selected-file strong { display:block; overflow-wrap:anywhere; }
.selected-file small { display:block; }
.file-icon { display:grid; flex:none; place-items:center; width:36px; height:36px; border-radius:8px; color:var(--mm-accent,#286d50); background:white; }
.file-error { color:#a02834; margin:0; font-size:var(--mm-meta,14px); }
.file-remove { --el-button-text-color:#9d3643; }
.check-form > .check-consent { display:flex; gap:9px; align-items:flex-start; font-weight:400; }
.check-consent input { flex:none; width:17px; height:17px; margin-top:4px; accent-color:var(--mm-accent,#286d50); }
.data-note,.muted,small { color:var(--mm-muted,#496b5d); font-size:var(--mm-meta,14px); }
.submit-actions { margin-top:15px; }
.submit-actions .el-button { min-width:min(168px,100%); }
.check-row { display:flex; align-items:flex-start; justify-content:space-between; flex-wrap:wrap; gap:7px 10px; border-top:1px solid var(--mm-border,#d3e7db); padding:11px 0; }
.check-row:last-child { padding-bottom:0; }
.check-row-body { overflow-wrap:anywhere; }
.check-row :deep(.el-tag) { min-height:26px; font-size:var(--mm-meta,14px); }
.check-row :deep(.el-tag--info) { --el-tag-text-color:#395648; --el-tag-bg-color:#edf4ef; --el-tag-border-color:#d6e6db; }
.check-row :deep(.el-tag--success) { --el-tag-text-color:#21623f; --el-tag-bg-color:#e7f3e9; --el-tag-border-color:#cfe6d6; }
.check-row :deep(.el-tag--warning) { --el-tag-text-color:#7c4b13; --el-tag-bg-color:#fff6e6; --el-tag-border-color:#f2dfb9; }
.row-actions { flex-basis:100%; margin-top:2px; }
.health-summary { display:grid; grid-template-columns:auto minmax(0,1fr); gap:7px 12px; margin:0 0 13px; }
.health-summary dt { color:var(--mm-muted,#496b5d); font-size:var(--mm-meta,14px); }
.health-summary dd { margin:0; white-space:pre-wrap; overflow-wrap:anywhere; }
.feedback { margin:0 0 12px; padding:9px 11px; border-radius:7px; background:#e5f4ea; }
.feedback.error { background:#fcecea; color:#922; }
@media (max-width:880px) { .checks-layout { grid-template-columns:minmax(0,1fr); } }
@media (max-width:450px) {
  .submit-actions .el-button { width:100%; }
  .health-summary { grid-template-columns:minmax(0,1fr); gap:4px; }
  .health-summary dd:not(:last-child) { margin-bottom:5px; }
}
</style>
