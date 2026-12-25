<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import { useRouter, useRoute } from 'vue-router';
import { clinicalGet, clinicalPost, setCookie } from '@/api/api';

const router = useRouter();
const route = useRoute();
const role = ref('');
const loading = ref(true);
const saving = ref(false);
const complete = ref(false);
const verified = ref(false);
const error = ref('');
const patient = reactive({full_name: '', sex: '', age: '', history: ''});
const doctor = reactive({full_name: '', hospital: '', department: '', professional_title: '', license_number: ''});
const account = reactive({username:'', contact:'', region:'', description:'', note:'', sex:'', age:'',
  contact_private:true, region_private:true, sex_private:true, age_private:true, note_private:true});
const isPatient = computed(() => role.value === 'patient');
const isAdmin = computed(() => role.value === 'admin');
const pending = computed(() => role.value === 'doctor_pending');
const title = computed(() => !role.value ? '个人资料' : isPatient.value ? '个人与健康档案' : isAdmin.value ? '管理员资料' : '个人与医师资料');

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
    for (const field of Object.keys(account)) if (data.account && field in data.account) account[field] = data.account[field];
  } catch (err) { error.value = err.response?.data?.detail || '资料加载失败，请重试。'; }
  finally { loading.value = false; }
}

async function save() {
  if (saving.value) return;
  error.value = '';
  const form = isPatient.value ? patient : doctor;
  const required = Object.keys(form).filter(key => key !== 'history');
  if (!isAdmin.value && !verified.value && required.some(key => !String(form[key]).trim())) {
    error.value = '请填写全部必填项。';
    return;
  }
  saving.value = true;
  try {
    const {username, ...accountDetails} = account;
    accountDetails.age = String(accountDetails.age ?? '');
    if (isAdmin.value || verified.value) {
      await clinicalPost('account-profile', accountDetails);
    } else {
      await clinicalPost(isPatient.value ? 'profile' : 'doctor-profile', {...form, account: accountDetails});
    }
    complete.value = true;
    if (route.query?.from === 'personal') router.push({name:'PersonalPage'});
    else if (isAdmin.value) router.push({name:'AdminPanel'});
    else if (!pending.value) router.push({name: isPatient.value ? 'PatientChecks' : 'PatientManagement'});
  } catch (err) { error.value = err.response?.data?.detail || '资料保存失败，请重试。'; }
  finally { saving.value = false; }
}
onMounted(load);
</script>

<template>
  <main class="account-setup">
    <section class="setup-card" aria-labelledby="setup-heading">
      <header>
        <div v-if="role" class="role-label">{{ isPatient ? '患者账号' : isAdmin ? '管理员账号' : pending ? '待审核医师账号' : '医师账号' }}</div>
        <h1 id="setup-heading">{{ title }}</h1>
        <p v-if="role">{{ isPatient ? '统一管理账号、个人资料及健康档案。' : isAdmin ? '管理您的账号联系信息与个人资料。' : '统一管理您的账号资料及医师执业信息。' }}</p>
      </header>
      <p v-if="loading" role="status">正在加载资料…</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button v-if="!loading && !role" type="button" class="secondary" @click="load">重新加载</button>
      <p v-if="pending && complete" class="status" role="status">资料已提交，等待管理员核验。审核通过后重新登录即可进入患者管理。</p>
      <p v-if="verified" class="status">资质已通过审核。普通资料仍可修改，执业资质的变更请联系管理员。</p>
      <form v-if="!loading && role" @submit.prevent="save">
        <fieldset :disabled="saving" class="account-fields">
          <h2>账号及个人资料</h2>
          <div class="two-fields">
            <label>账号名 <input :value="account.username" disabled /></label>
            <label>联系方式 <small>选填</small><input v-model="account.contact" maxlength="120" placeholder="电话或邮箱" /></label>
          </div>
          <div v-if="!isPatient" class="two-fields">
            <label>性别 <select v-model="account.sex"><option value="">请选择</option><option>男</option><option>女</option></select></label>
            <label>年龄 <input v-model="account.age" type="number" min="0" max="130" placeholder="选填，周岁" /></label>
          </div>
          <label>地区 <small>选填</small><input v-model="account.region" maxlength="160" placeholder="所在地" /></label>
          <label>个人简介 <small>选填</small><textarea v-model="account.description" maxlength="1000" rows="2" /></label>
          <label>个人备注 <small>选填</small><textarea v-model="account.note" maxlength="1000" rows="2" /></label>
        </fieldset>
        <fieldset v-if="isPatient" :disabled="saving">
          <h2>患者健康档案</h2>
          <label>姓名 <input v-model="patient.full_name" maxlength="100" required placeholder="请输入姓名" /></label>
          <div class="two-fields">
            <label>性别 <select v-model="patient.sex" required><option value="">请选择</option><option>男</option><option>女</option></select></label>
            <label>年龄 <input v-model="patient.age" required maxlength="30" placeholder="例如 45 岁" /></label>
          </div>
          <label>既往病史、过敏史等 <small>选填</small><textarea v-model="patient.history" maxlength="2000" rows="4" placeholder="可补充慢性疾病、手术史或药物过敏情况" /></label>
        </fieldset>
        <fieldset v-else-if="!isAdmin" :disabled="saving || verified">
          <h2>医师执业资料</h2>
          <label>医师姓名 <input v-model="doctor.full_name" required maxlength="100" placeholder="请输入姓名" /></label>
          <label>执业医疗机构 <input v-model="doctor.hospital" required maxlength="160" placeholder="医院或医疗机构名称" /></label>
          <div class="two-fields">
            <label>科室 <input v-model="doctor.department" required maxlength="80" placeholder="例如 呼吸内科" /></label>
            <label>职称 <input v-model="doctor.professional_title" required maxlength="80" placeholder="例如 主治医师" /></label>
          </div>
          <label>医师执业证书编号 <input v-model="doctor.license_number" required maxlength="100" autocomplete="off" placeholder="填写用于资质核验的编号" /></label>
        </fieldset>
        <details class="privacy-settings">
          <summary>个人资料可见性</summary>
          <p>勾选后仅本人可查看相应资料；健康史与医师资质按临床业务权限访问。</p>
          <div class="privacy-options">
            <label><input type="checkbox" v-model="account.contact_private" />联系方式</label>
            <label><input type="checkbox" v-model="account.region_private" />地区</label>
            <label><input type="checkbox" v-model="account.sex_private" />性别</label>
            <label><input type="checkbox" v-model="account.age_private" />年龄</label>
            <label><input type="checkbox" v-model="account.note_private" />个人备注</label>
          </div>
        </details>
        <div class="actions">
          <button type="submit" class="primary" :disabled="saving">{{ saving ? '保存中…' : pending ? (complete ? '更新资质资料' : '提交审核资料') : '保存' }}</button>
          <button v-if="pending && complete" type="button" class="secondary" @click="router.push({name: 'PersonalPage'})">返回个人主页</button>
          <button v-if="verified" type="button" class="secondary" @click="router.push({name:'PatientManagement'})">返回患者管理</button>
        </div>
      </form>
    </section>
  </main>
</template>

<style scoped>
.account-setup { flex: 1; min-width: 0; overflow: auto; padding: clamp(1rem, 4vw, 3rem); background:var(--mm-background,#f0f5f9); color:var(--mm-ink,#243349); }
.setup-card { max-width: 680px; margin: 0 auto; background:#fff; border:1px solid var(--mm-border,#dce5ed); box-shadow:0 8px 24px #1b3d5c0f; border-radius:var(--mm-radius,12px); padding:clamp(1.25rem, 4vw, 2.4rem); }
.role-label { color:var(--mm-accent,#166d91); font-size:.9rem; font-weight:700; }
h1 { font-size: 1.7rem; margin: .5rem 0; } header p { color:#53677b; line-height:1.6; margin:0 0 1.4rem; }
fieldset { margin: 0 0 1.5rem; padding: 0; border: 0; min-width: 0; display: grid; gap: 1.15rem; }
fieldset h2 { font-size:1.1rem; margin:.25rem 0 0; color:var(--mm-accent,#166d91); border-bottom:1px solid var(--mm-border,#dce5ed); padding-bottom:.4rem; }
.privacy-settings { border:1px solid var(--mm-border,#dce5ed); border-radius:8px; padding:.8rem; }
.privacy-settings summary { cursor:pointer; font-weight:600; }.privacy-settings p { color:#53677b; font-size:.85rem; }
.privacy-options { display:flex; flex-wrap:wrap; gap:.8rem; }.privacy-options label { display:flex; align-items:center; gap:.3rem; }.privacy-options input {width:auto;}
label { display: grid; gap: .4rem; font-weight: 600; font-size: .95rem; }
small { font-weight:400; color:#65788c; }
input, select, textarea { box-sizing: border-box; width:100%; padding: .75rem .85rem; font:inherit; font-weight:400; border:1px solid #becdd9; border-radius:7px; background:#fff; color:#243349; }
input:focus, select:focus, textarea:focus { outline:2px solid var(--mm-accent,#166d91); border-color:var(--mm-accent,#166d91); }
textarea { resize: vertical; } .two-fields { display:grid; grid-template-columns:1fr 1fr; gap:1rem; }
.actions { display:flex; gap:.75rem; flex-wrap:wrap; margin-top:1.5rem; }
button { padding:.75rem 1.2rem; border-radius:7px; cursor:pointer; font:inherit; font-weight:600; }
.primary { color:#fff; border:1px solid var(--mm-accent,#166d91); background:var(--mm-accent,#166d91); } .secondary { color:var(--mm-accent,#166d91); border:1px solid var(--mm-border,#b5c7d7); background:white; }
button:disabled { opacity:.55; cursor:default; } .status, .error { padding:.75rem; border-radius:7px; line-height:1.5; }
.status { color:#166044; background:#eaf6ef; } .error { color:#9d2424; background:#fff0f0; }
@media(max-width:650px){.two-fields {grid-template-columns:1fr;} .account-setup {padding:.7rem;} }
</style>
