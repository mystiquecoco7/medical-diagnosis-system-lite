<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import { clinicalGet, clinicalPost, setCookie } from '@/api/api';

const router = useRouter();
const role = ref('');
const loading = ref(true);
const saving = ref(false);
const complete = ref(false);
const verified = ref(false);
const error = ref('');
const patient = reactive({full_name: '', sex: '', age: '', history: ''});
const doctor = reactive({full_name: '', hospital: '', department: '', professional_title: '', license_number: ''});
const isPatient = computed(() => role.value === 'patient');
const pending = computed(() => role.value === 'doctor_pending');
const title = computed(() => !role.value ? '完善个人资料' : isPatient.value ? '完善健康档案' : '完善医师资料');

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const {data} = await clinicalGet('onboarding');
    role.value = data.role;
    setCookie('role', data.role);
    complete.value = data.complete;
    verified.value = Boolean(data.data.verified_at);
    const form = isPatient.value ? patient : doctor;
    for (const field of Object.keys(form)) form[field] = data.data[field] || '';
  } catch (err) { error.value = err.response?.data?.detail || '资料加载失败，请重试。'; }
  finally { loading.value = false; }
}

async function save() {
  if (saving.value || verified.value) return;
  error.value = '';
  const form = isPatient.value ? patient : doctor;
  const required = Object.keys(form).filter(key => key !== 'history');
  if (required.some(key => !String(form[key]).trim())) {
    error.value = '请填写全部必填项。';
    return;
  }
  saving.value = true;
  try {
    await clinicalPost(isPatient.value ? 'profile' : 'doctor-profile', form);
    complete.value = true;
    if (!pending.value) router.push({name: 'ClinicalWorkspace'});
  } catch (err) { error.value = err.response?.data?.detail || '资料保存失败，请重试。'; }
  finally { saving.value = false; }
}
onMounted(load);
</script>

<template>
  <main class="account-setup">
    <section class="setup-card" aria-labelledby="setup-heading">
      <header>
        <div v-if="role" class="role-label">{{ isPatient ? '患者账号' : pending ? '待审核医师账号' : '医师账号' }}</div>
        <h1 id="setup-heading">{{ title }}</h1>
        <p v-if="role">{{ isPatient ? '填写基础健康信息，以便医师核对身份和检查资料。' : '请填写与资质一致的执业资料，供管理人员核验。' }}</p>
      </header>
      <p v-if="loading" role="status">正在加载资料…</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button v-if="!loading && !role" type="button" class="secondary" @click="load">重新加载</button>
      <p v-if="pending && complete" class="status" role="status">资料已提交，等待管理员核验。审核通过后重新登录即可进入检查工作台。</p>
      <p v-if="verified" class="status">资质已通过审核。如需修改，请联系管理员。</p>
      <form v-if="!loading && role" @submit.prevent="save">
        <fieldset v-if="isPatient" :disabled="saving">
          <label>姓名 <input v-model="patient.full_name" maxlength="100" required placeholder="请输入姓名" /></label>
          <div class="two-fields">
            <label>性别 <select v-model="patient.sex" required><option value="">请选择</option><option>男</option><option>女</option><option>其他</option><option>未说明</option></select></label>
            <label>年龄 <input v-model="patient.age" required maxlength="30" placeholder="例如 45 岁" /></label>
          </div>
          <label>既往病史、过敏史等 <small>选填</small><textarea v-model="patient.history" maxlength="2000" rows="4" placeholder="可补充慢性疾病、手术史或药物过敏情况" /></label>
        </fieldset>
        <fieldset v-else :disabled="saving || verified">
          <label>医师姓名 <input v-model="doctor.full_name" required maxlength="100" placeholder="请输入姓名" /></label>
          <label>执业医疗机构 <input v-model="doctor.hospital" required maxlength="160" placeholder="医院或医疗机构名称" /></label>
          <div class="two-fields">
            <label>科室 <input v-model="doctor.department" required maxlength="80" placeholder="例如 呼吸内科" /></label>
            <label>职称 <input v-model="doctor.professional_title" required maxlength="80" placeholder="例如 主治医师" /></label>
          </div>
          <label>医师执业证书编号 <input v-model="doctor.license_number" required maxlength="100" autocomplete="off" placeholder="填写用于资质核验的编号" /></label>
        </fieldset>
        <div class="actions">
          <button v-if="!verified" type="submit" class="primary" :disabled="saving">{{ saving ? '保存中…' : pending ? (complete ? '更新资质资料' : '提交审核资料') : '保存并进入工作台' }}</button>
          <button v-if="pending && complete" type="button" class="secondary" @click="router.push({name: 'PersonalPage'})">返回个人主页</button>
          <button v-if="verified" type="button" class="primary" @click="router.push({name:'ClinicalWorkspace'})">进入工作台</button>
        </div>
      </form>
    </section>
  </main>
</template>

<style scoped>
.account-setup { flex: 1; min-width: 0; overflow: auto; padding: clamp(1rem, 4vw, 3rem); background: #f0f5f9; color: #243349; }
.setup-card { max-width: 680px; margin: 0 auto; background:#fff; border: 1px solid #dce5ed; box-shadow: 0 12px 32px #1b3d5c12; border-radius: 18px; padding: clamp(1.25rem, 4vw, 2.4rem); }
.role-label { color: #166d91; font-size:.9rem; font-weight: 700; }
h1 { font-size: 1.7rem; margin: .5rem 0; } header p { color:#53677b; line-height:1.6; margin:0 0 1.4rem; }
fieldset { margin: 0; padding: 0; border: 0; min-width: 0; display: grid; gap: 1.15rem; }
label { display: grid; gap: .4rem; font-weight: 600; font-size: .95rem; }
small { font-weight:400; color:#65788c; }
input, select, textarea { box-sizing: border-box; width:100%; padding: .75rem .85rem; font:inherit; font-weight:400; border:1px solid #becdd9; border-radius:7px; background:#fff; color:#243349; }
input:focus, select:focus, textarea:focus { outline:2px solid #8bc8e2; border-color:#166d91; }
textarea { resize: vertical; } .two-fields { display:grid; grid-template-columns:1fr 1fr; gap:1rem; }
.actions { display:flex; gap:.75rem; flex-wrap:wrap; margin-top:1.5rem; }
button { padding:.75rem 1.2rem; border-radius:7px; cursor:pointer; font:inherit; font-weight:600; }
.primary { color:#fff; border:1px solid #166d91; background:#166d91; } .secondary { color:#166d91; border:1px solid #b5c7d7; background:white; }
button:disabled { opacity:.55; cursor:default; } .status, .error { padding:.75rem; border-radius:7px; line-height:1.5; }
.status { color:#166044; background:#eaf6ef; } .error { color:#9d2424; background:#fff0f0; }
@media(max-width:650px){.two-fields {grid-template-columns:1fr;} .account-setup {padding:.7rem;} }
</style>
