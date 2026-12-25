<script setup>
import { computed } from 'vue';

const props = defineProps({
  label: { type: String, required: true },
  heading: { type: String, default: '' },
  busy: Boolean,
  steps: { type: Array, default: () => [] },
  active: { type: Number, default: 0 },
  progressLabel: { type: String, default: '已处理的阶段' },
});
const stepItems = computed(() => props.steps.map((step, index) => typeof step === 'string' ? {
  label: step, state: index < props.active ? 'done' : index === props.active ? 'running' : 'queued',
} : step));
const eligible = computed(() => stepItems.value.filter(step => step.state !== 'skipped').length);
const handled = computed(() => stepItems.value.filter(step => ['done', 'unavailable', 'partial'].includes(step.state)).length);
const statusText = {unavailable: '未取得结果', partial: '部分完成', skipped: '本次跳过'};
</script>

<template>
  <section class="screening-progress" :class="{busy}" :aria-label="heading || label">
    <div class="progress-header">
      <div class="progress-copy" aria-live="polite">
        <h3><i aria-hidden="true" />{{ heading || label }}</h3>
        <p v-if="heading" class="progress-status">{{ label }}</p>
      </div>
      <span v-if="eligible" class="progress-count"><strong>{{ handled }}</strong> / {{ eligible }} 已处理</span>
    </div>
    <div v-if="eligible" class="progress-track" role="progressbar" :aria-label="progressLabel"
      :aria-valuenow="handled" :aria-valuemax="eligible">
      <span :style="{ width: `${handled / eligible * 100}%` }" />
    </div>
    <ol v-if="stepItems.length" class="progress-steps" :style="{ '--step-count': stepItems.length }">
      <li v-for="step in stepItems" :key="step.label" :data-state="step.state"
        :aria-current="step.state === 'running' ? 'step' : undefined">
        <span>{{ step.label }}</span><small v-if="statusText[step.state]">{{ statusText[step.state] }}</small>
      </li>
    </ol>
    <div v-if="!eligible && busy" class="progress-sweep" aria-hidden="true"><span /></div>
    <slot name="details" />
  </section>
</template>

<style scoped>
.screening-progress { padding:1rem 1.1rem; margin:.75rem 0; color:#e7f8ff; font:400 .9rem/1.45 system-ui,sans-serif; border:1px solid #3c667f; border-radius:.85rem; box-shadow:0 7px 20px #10344c1a;
  background:radial-gradient(ellipse at 100% 0,#11606e55,transparent 62%),linear-gradient(110deg,#102239,#172e46 68%,#173648); }
.progress-header { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:.55rem 1rem; }
.progress-copy h3 { display:flex; align-items:center; gap:.55rem; margin:0; line-height:1.25; font-size:1.1rem; letter-spacing:.02em; }
.progress-copy .progress-status { margin:.33rem 0 0; color:#aed9ed; font-size:.83rem; }
.progress-copy i { display:block; width:.5rem; height:.5rem; border-radius:50%; background:#73e4d5; flex:none; }
.busy .progress-copy i { animation:signal 1.7s ease-in-out infinite alternate; }
.progress-count { color:#bad6e4; font-size:.78rem; font-variant-numeric:tabular-nums; white-space:nowrap; }
.progress-count strong { color:#ebfaff; font-size:1.12rem; }
.progress-steps { display:grid; grid-template-columns:repeat(var(--step-count),minmax(0,1fr)); gap:.65rem; padding:0; margin:.76rem 0 0; list-style:none; }
.progress-steps li { border-top:2px solid #4e697e; padding:.4rem .15rem 0; color:#b7cbda; font-size:.82rem; overflow-wrap:anywhere; }
.progress-steps [data-state='done'] { border-color:#62cfc1; color:#e6f6fc; }
.progress-steps [data-state='running'] { border-color:#a4ffee; color:#efffff; font-weight:650; background:linear-gradient(180deg,#8bffed24,transparent); }
.progress-steps [data-state='unavailable'] { border-color:#e7b97c; color:#ffdbad; }
.progress-steps [data-state='partial'] { border-color:#dfbf9d; color:#f5d2ac; }
.progress-steps [data-state='skipped'] { border-top-style:dashed; color:#b4c5d2; }
.progress-steps small { display:block; }
.progress-track { height:7px; margin-top:.8rem; border-radius:999px; overflow:hidden; background:#89b7cf33; }
.progress-track span { display:block; height:100%; border-radius:inherit; background:linear-gradient(90deg,#419bdc,#60d4e8 65%,#92f4d9); transition:width .28s ease; }
.progress-sweep { height:4px; border-radius:999px; margin-top:.55rem; overflow:hidden; background:#37596e; }
.progress-sweep span { display:block; height:100%; width:38%; border-radius:inherit; background:linear-gradient(90deg,#3ba8ff,#6df4de); animation:progress-sweep 1.65s ease-in-out infinite; }
@keyframes progress-sweep { from { transform:translateX(-100%); } to { transform:translateX(265%); } }
@keyframes signal { from { box-shadow:0 0 .2rem #5ce8dc44; } to { box-shadow:0 0 .75rem #5ce8dccc; } }
@media(max-width:680px) { .progress-steps { grid-template-columns:repeat(auto-fit,minmax(95px,1fr)); } }
@media (prefers-reduced-motion:reduce) { .progress-sweep span,.busy .progress-copy i { animation:none; } .progress-sweep span { margin-inline:auto; } .progress-track span { transition:none; } }
</style>
