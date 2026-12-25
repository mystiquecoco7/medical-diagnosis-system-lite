<script setup>
import { computed } from 'vue';
import ScreeningProgress from './ScreeningProgress.vue';

const props = defineProps({
  execution: { type: Object, default: null },
});

const primaryStages = [
  {label: '影像特征提取', keys: ['yolo', 'resnet']},
  {label: '主诉语义编码', keys: ['text']},
  {label: '双向图文融合', keys: ['fusion']},
  {label: '九类异常评分', keys: ['score']},
  {label: '结构化证据归档', keys: ['evidence', 'save']},
];
const details = {
  prepare: '胸片解码与输入校验', yolo: 'YOLO 多类定位', resnet: 'ResNet18 全局网格特征',
  text: '主诉症状、否认与病程编码', fusion: 'ROI Align 区域对齐与双向交叉注意力',
  score: '影像基线与主诉修正评分', medgemma: '本地 MedGemma 图文复核',
  evidence: '按来源汇总结构化证据', save: '保存筛查草稿',
};
const statusLabels = {queued: '等待', running: '进行中', done: '完成', skipped: '本次跳过', unavailable: '未取得结果'};
const executionDetails = computed(() => Object.entries(details)
  .map(([key, label]) => ({label, state: props.execution?.[key]})).filter(step => step.state));
const steps = computed(() => primaryStages.flatMap(({label, keys}) => {
  const states = keys.map(key => props.execution?.[key]).filter(Boolean);
  if (!states.length) return [];
  const state = ['running', 'queued', 'unavailable', 'done', 'skipped'].find(value => states.includes(value));
  return [{label, state: state === 'unavailable' && states.includes('done') ? 'partial' : state}];
}));
const headline = computed(() => {
  if (props.execution?.medgemma === 'running') return '正在复核 · 本地 MedGemma';
  const current = steps.value.find(step => step.state === 'running');
  return current ? `正在处理 · ${current.label}` : '正在校验输入';
});
</script>

<template>
  <ScreeningProgress heading="本地多模态筛查" :label="headline" :steps="steps" busy
    progress-label="已处理的本地筛查阶段">
    <template #details>
      <details v-if="executionDetails.length" class="execution-details">
        <summary>模型与执行详情</summary>
        <dl>
          <div v-for="step in executionDetails" :key="step.label">
            <dt>{{ step.label }}</dt><dd :data-state="step.state">{{ statusLabels[step.state] }}</dd>
          </div>
        </dl>
      </details>
    </template>
  </ScreeningProgress>
</template>

<style scoped>
.execution-details { margin-top:.85rem; padding-top:.65rem; border-top:1px solid #d0edff30; }
.execution-details summary { cursor:pointer; color:#a5d7ef; font-size:.83rem; width:fit-content; }
.execution-details dl { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr)); gap:.45rem 1.1rem; margin:.65rem 0 .15rem; }
.execution-details dl div { display:flex; justify-content:space-between; gap:.4rem; align-items:start; }
.execution-details dt { color:#dbedf6; font-size:.8rem; }
.execution-details dd { margin:0; white-space:nowrap; color:#a8bfcd; font-size:.75rem; }
.execution-details dd[data-state='done'] { color:#9ee4d5; }
.execution-details dd[data-state='running'] { color:#b2fbed; }
.execution-details dd[data-state='unavailable'] { color:#ffd298; }
</style>
