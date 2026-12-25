<script setup>
import { nextTick, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ArrowDown, ArrowRight, Promotion } from '@element-plus/icons-vue';
import { clinicalPost } from '@/api/api';

const router = useRouter();
const topics = [
  { question: '如何提交检查？', answer: '打开「我的检查」，选择医生，填写主诉或上传胸片，确认后提交。医生处理后可在同一页面查看进度。', route: 'PatientChecks' },
  { question: '在哪里查看历次病历？', answer: '打开「历次病历查询」，可以查看医生的结论和建议、切换报告版本，或下载 PDF。', route: 'PatientHistory' },
  { question: '怎样关联医生？', answer: '医生发起关联申请后，进入「我的检查」，在医生关联申请中选择同意或拒绝。', route: 'PatientChecks' },
  { question: '如何补充健康档案？', answer: '进入「完善资料」，补充个人信息和健康史，点击「保存」。', route: 'AccountSetup' },
];
const messages = ref([]);
const question = ref('');
const consent = ref(false);
const busy = ref(false);
const remaining = ref(null);
const error = ref('');
const conversation = ref(null);
const following = ref(true);

function trackScroll() {
  const view = conversation.value;
  if (view) following.value = view.scrollHeight - view.scrollTop - view.clientHeight < 56;
}

async function scrollToLatest(force = false) {
  await nextTick();
  const view = conversation.value;
  if (view && (force || following.value)) {
    view.scrollTop = view.scrollHeight;
    following.value = true;
  }
}

function chooseTopic(topic) {
  if (busy.value) return;
  messages.value.push({ role: 'patient', text: topic.question }, { role: 'assistant', text: topic.answer, route: topic.route, source: '系统指引' });
  scrollToLatest(true);
}
async function ask() {
  if (busy.value || !consent.value || !question.value.trim()) return;
  const text = question.value.trim();
  busy.value = true;
  error.value = '';
  const last = messages.value.at(-1);
  if (last?.role !== 'patient' || last.text !== text) messages.value.push({ role: 'patient', text });
  scrollToLatest(true);
  try {
    const {data} = await clinicalPost('assistant', {question: text, cloudConsent: true});
    messages.value.push({role: 'assistant', text: data.data.answer, source: '云端 AI'});
    remaining.value = data.data.remaining;
    question.value = '';
  } catch (err) {
    error.value = err.response?.data?.detail || '助手暂时不可用，请重试。';
  } finally {
    busy.value = false;
    consent.value = false;
    scrollToLatest();
  }
}
</script>

<template>
  <main class="patient-assistant">
    <section class="assistant-panel" aria-labelledby="assistant-title">
      <header class="assistant-header">
        <div class="mascot" aria-hidden="true"><i class="hair"></i><i class="face"></i><i class="coat"></i><i class="hand"></i></div>
        <div><h1 id="assistant-title">AI 小助手</h1><p>检查流程、病历查询与健康科普</p></div>
      </header>
      <div ref="conversation" class="conversation" role="log" aria-label="对话消息" tabindex="0" @scroll="trackScroll">
        <section v-if="!messages.length" class="starter" aria-label="常见问题">
          <h2>今天需要什么帮助？</h2>
          <div class="topic-list"><button v-for="topic in topics" :key="topic.question" @click="chooseTopic(topic)">{{ topic.question }} <el-icon><ArrowRight /></el-icon></button></div>
        </section>
        <article v-for="(message, index) in messages" :key="index" :class="['message', message.role]">
          <small>{{ message.role === 'patient' ? '我' : message.source }}</small>
          <p>{{ message.text }}</p>
          <el-button v-if="message.route" type="primary" link @click="router.push({name: message.route})">打开对应页面</el-button>
        </article>
        <p v-if="busy" class="typing" role="status">助手正在回答<span aria-hidden="true">···</span></p>
      </div>
      <form class="composer" @submit.prevent="ask">
        <el-button v-if="!following" class="latest" :icon="ArrowDown" size="small" @click="scrollToLatest(true)">回到最新消息</el-button>
        <label class="field-label" for="assistant-question">向云端 AI 提问</label>
        <textarea id="assistant-question" v-model="question" maxlength="500" rows="2" placeholder="例如：胸片报告里的‘肺实变’是什么意思？" :disabled="busy" @keydown.ctrl.enter.prevent="ask" />
        <p class="muted">请勿输入姓名、联系方式或个人检查资料。查看个人诊疗结论，请以医生发布的报告为准。</p>
        <label class="consent"><input v-model="consent" type="checkbox" :disabled="busy" /> 同意发送本次问题</label>
        <div class="send-row"><small>{{ question.length }}/500<span v-if="remaining !== null"> · 剩余 {{ remaining }} 次</span></small>
          <el-button type="primary" native-type="submit" :icon="Promotion" :loading="busy" :disabled="!consent || !question.trim()">发送问题</el-button></div>
        <p v-if="error" role="alert" class="assistant-error">{{ error }}</p>
      </form>
    </section>
  </main>
</template>

<style scoped>
.patient-assistant { flex:1; min-width:0; min-height:0; overflow:auto; padding:var(--mm-gutter,1rem); background:var(--mm-background,#f0f8f3); color:var(--mm-ink,#19392d); font-family:system-ui,sans-serif; }
.assistant-panel { max-width:920px; min-height:min(650px,100%); height:100%; margin:0 auto; background:#fff; border:1px solid var(--mm-border,#d3e7db); border-radius:var(--mm-radius,12px); display:grid; grid-template-rows:auto minmax(8rem,1fr) auto; overflow:hidden; }
.assistant-header { display:flex; align-items:center; gap:1rem; background:var(--mm-rail,#e3f3e9); border-bottom:1px solid var(--mm-border,#d3e7db); padding:.8rem 1.3rem; }
.assistant-header h1 { margin:0; font-size:1.5rem; } .assistant-header p { margin:.25rem 0 0; color:var(--mm-muted,#496b5d); font-size:.92rem; }
.mascot { position:relative; width:70px; height:70px; flex:none; border-radius:50%; background:#c7e9d5; overflow:hidden; }
.mascot i { position:absolute; display:block; } .hair { width:35px; height:38px; left:15px; top:9px; background:#21364e; border-radius:45% 55% 38% 38%; }
.face { left:18px; top:17px; width:29px; height:29px; background:radial-gradient(circle at 24% 48%,#21364e 1.6px,transparent 2.2px),radial-gradient(circle at 74% 48%,#21364e 1.6px,transparent 2.2px),#f7c9a9; border-radius:45% 45% 52% 52%; }
.face::after { content:''; position:absolute; width:8px; height:4px; border-bottom:2px solid #9a4c53; border-radius:50%; top:17px; left:10px; }
.coat { left:11px; top:43px; width:44px; height:29px; border-radius:45% 45% 0 0; background:conic-gradient(from 150deg at 49% 0%,#238a8b 0deg 60deg,#fff 60deg); }
.hand { left:53px; top:35px; width:11px; height:16px; border-radius:7px; transform:rotate(24deg); background:#f7c9a9; animation:wave 4s ease-in-out 2; }
@keyframes wave { 10%,26% { transform:rotate(-8deg); } 18%,32% { transform:rotate(24deg); } } @media(prefers-reduced-motion:reduce) { .hand { animation:none; } }
.conversation { overflow:auto; display:flex; flex-direction:column; gap:.8rem; padding:clamp(.8rem,2vw,1.35rem); }
.starter { width:min(100%,34rem); margin:auto; } .starter h2 { font-size:1.2rem; margin:0 0 .8rem; }
.topic-list { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr)); gap:.6rem; }
.topic-list button { display:flex; justify-content:space-between; align-items:center; gap:.5rem; text-align:left; padding:.75rem; background:var(--mm-accent-light,#eaf6ee); color:var(--mm-accent,#286d50); border:1px solid var(--mm-border,#d3e7db); border-radius:.7rem; cursor:pointer; font:inherit; }
.topic-list button:hover { background:var(--mm-selected,#ccead9); }
.message { max-width:88%; padding:.7rem .95rem; border-radius:.8rem; background:#f3f7f4; align-self:flex-start; overflow-wrap:anywhere; }
.message.patient { align-self:flex-end; background:var(--mm-avatar,#d8efe1); } .message p { white-space:pre-wrap; line-height:1.65; margin:.3rem 0; }
.typing { color:var(--mm-accent,#286d50); font-size:.9rem; margin:0; } .typing span { letter-spacing:.12em; }
.composer { position:relative; border-top:1px solid var(--mm-border,#d3e7db); padding:.9rem clamp(.8rem,2vw,1.35rem); background:#fbfdfb; }
.latest { position:absolute; right:1rem; top:-2.25rem; } .field-label { font-weight:650; }
textarea { display:block; box-sizing:border-box; width:100%; margin-top:.4rem; padding:.65rem; border:1px solid var(--mm-border,#d3e7db); border-radius:.6rem; font:inherit; resize:vertical; max-height:8rem; color:inherit; }
.muted,small { color:var(--mm-muted,#496b5d); font-size:.81rem; } .muted { margin:.4rem 0 .55rem; }
.consent,.send-row { display:flex; align-items:center; gap:.55rem; } .send-row { justify-content:space-between; margin-top:.55rem; }
.assistant-error { margin:.55rem 0 0; color:#a12b2b; }
.consent input { accent-color:var(--mm-accent,#286d50); }
</style>
