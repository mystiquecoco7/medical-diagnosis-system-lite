<script setup>
import { reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import { register } from '@/api/api';

const router = useRouter();
const form = reactive({ userName: '', userContact: '', department: '', userPassword: '', confirmation: '', consentAccepted: false, role: 'patient' });
const submitting = ref(false);
const noticeVisible = ref(false);
const error = ref('');
const registeredName = ref('');
const registeredRole = ref('');

async function submit() {
  if (submitting.value || registeredName.value) return;
  error.value = '';
  const userName = form.userName.trim();
  const userContact = form.userContact.trim();
  if (userName.length < 2) error.value = '用户名至少需要两个字符。';
  else if (userContact && !/^(?:[^\s@]+@[^\s@]+\.[^\s@]+|\+?[0-9]{6,20})$/.test(userContact)) error.value = '请输入有效的邮箱或联系电话。';
  else if (form.userPassword.length < 8 || !form.userPassword.trim()) error.value = '请输入至少 8 个字符的密码。';
  else if (form.userPassword !== form.confirmation) error.value = '两次输入的密码不一致。';
  else if (!form.consentAccepted) error.value = '请阅读并同意注册须知。';
  if (error.value) return;

  submitting.value = true;
  try {
    const { data } = await register({
      userName, userContact, department: form.department.trim(),
      userPassword: form.userPassword, consentAccepted: form.consentAccepted, role: form.role,
    });
    if (data.code !== 0) {
      error.value = data.msg || '注册未成功，请重试。';
      return;
    }
    const expectedRole = form.role === 'patient' ? 'patient' : 'doctor_pending';
    if (data.role !== expectedRole) {
      error.value = '后端返回的身份与所选身份不一致，请联系管理员核对该账号。';
      return;
    }
    registeredName.value = data.username;
    registeredRole.value = data.role;
    form.userPassword = '';
    form.confirmation = '';
  } catch (err) {
    const detail = err.response?.data?.detail;
    error.value = typeof detail === 'string' ? detail : (err.message?.includes('当前后端版本') ? err.message : '注册未成功，请检查表单或确认后端服务已启动。');
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <main class="registration">
    <section class="registration-panel" aria-labelledby="registration-title">
      <img class="brand" src="/images/mkty_cn_light.svg" alt="MMADS 智慧医疗系统" />
      <h1 id="registration-title">注册演示账号</h1>
      <p class="subtitle">患者可直接注册；医生账号需管理员核验资质。当前为演示版本，请使用合成资料。</p>

      <div v-if="registeredName" class="registration-result" role="status">
        <h2>注册成功</h2>
        <p>请使用用户名 <strong>{{ registeredName }}</strong> 登录。</p>
        <p v-if="registeredRole === 'patient'">账号身份：患者。登录后进入「我的检查」。</p>
        <p v-if="registeredRole === 'doctor_pending'">医师账号等待管理员核验，核验前无法发起筛查。</p>
        <button type="button" class="primary" @click="router.push({ name: 'Login', query: { username: registeredName } })">去登录</button>
      </div>
      <form v-else novalidate @submit.prevent="submit">
        <div class="registration-fields">
          <label for="register-role">申请身份
            <select id="register-role" v-model="form.role">
              <option value="patient">患者</option>
              <option value="doctor">医生（需审核）</option>
            </select>
          </label>
          <label for="register-username">用户名
            <input id="register-username" v-model="form.userName" autocomplete="username" maxlength="60" required />
          </label>
          <label for="register-contact">联系方式 <small>选填，可用于登录</small>
            <input id="register-contact" v-model="form.userContact" autocomplete="off" placeholder="邮箱或电话" maxlength="120" />
          </label>
          <label v-if="form.role === 'doctor'" for="register-department">科室 <small>选填</small>
            <input id="register-department" v-model="form.department" maxlength="80" />
          </label>
          <div class="password-fields">
            <label for="register-password">密码
              <input id="register-password" v-model="form.userPassword" type="password" autocomplete="new-password" minlength="8" maxlength="128" required placeholder="至少 8 个字符" />
            </label>
            <label for="register-confirmation">确认密码
              <input id="register-confirmation" v-model="form.confirmation" type="password" autocomplete="new-password" maxlength="128" required />
            </label>
          </div>
        </div>
        <div class="consent">
          <input id="register-consent" v-model="form.consentAccepted" type="checkbox" />
          <label for="register-consent">我已阅读并同意</label>
          <button type="button" class="link-button" @click="noticeVisible = true">《注册须知》</button>
        </div>
        <p v-if="error" class="form-error" role="alert">{{ error }}</p>
        <button type="submit" class="primary" :disabled="submitting">{{ submitting ? '正在注册…' : '创建账号' }}</button>
        <router-link class="return-link" :to="{ name: 'Login' }">已有账号，返回登录</router-link>
      </form>
    </section>
    <el-dialog v-model="noticeVisible" title="注册须知" width="min(480px, 92vw)">
      <p>本账号用于课程演示。请使用示例资料，勿提交真实患者信息。本系统的筛查结果需要人工复核。</p>
      <template #footer>
        <el-button @click="noticeVisible = false">关闭</el-button>
        <el-button type="primary" @click="form.consentAccepted = true; noticeVisible = false">同意</el-button>
      </template>
    </el-dialog>
  </main>
</template>

<style scoped>
.registration { padding: clamp(1rem, 5vw, 4rem) 1rem; min-height: 100vh; background: #f3f7f8; color: #163340; }
.registration-panel { box-sizing: border-box; max-width: 520px; margin: 0 auto; padding: clamp(1.25rem, 5vw, 2.5rem); background: white; border: 1px solid #d8e4e8; border-radius: 1rem; }
.brand { display: block; width: min(230px, 100%); margin-bottom: 1.2rem; }
h1 { font-size: 1.75rem; margin: 0; }
h2 { font-size: 1.25rem; margin: 0; }
.subtitle { color: #4f6470; margin: .65rem 0 1.5rem; }
.registration-fields { display: grid; gap: .9rem; }
.registration-fields label { display: grid; gap: .35rem; min-width: 0; font-weight: 600; }
.registration-fields small { font-weight: normal; color: #4f6470; }
.registration-fields input, .registration-fields select { box-sizing: border-box; width: 100%; padding: .65rem .75rem; border: 1px solid #adbec6; border-radius: .4rem; font: inherit; font-weight: normal; }
.password-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .75rem; }
.consent { display: flex; align-items: center; flex-wrap: wrap; gap: .4rem; margin: 1rem 0; }
.link-button { border: 0; padding: 0; color: #116475; background: none; text-decoration: underline; cursor: pointer; }
.primary { width: 100%; padding: .72rem 1rem; border: 0; border-radius: .4rem; color: white; background: #126775; cursor: pointer; font-weight: 600; }
.primary:disabled { opacity: .65; cursor: wait; }
.form-error { color: #9f272b; margin: .7rem 0; }
.return-link { display: block; margin-top: 1rem; text-align: center; color: #116475; }
.registration-result { padding: 1rem; border: 1px solid #b7d7d9; border-radius: .5rem; }
@media (max-width: 440px) { .password-fields { grid-template-columns: 1fr; } }
</style>
