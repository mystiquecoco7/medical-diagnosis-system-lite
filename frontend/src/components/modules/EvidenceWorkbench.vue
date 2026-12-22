<script setup>
import { computed, nextTick, ref, watch } from 'vue';

const props = defineProps({
  evidence: { type: Array, required: true },
  image: { type: String, default: '' },
  imageInfo: { type: Object, default: null },
  heatmap: { type: String, default: '' },
  candidateImage: { type: String, default: '' },
  attentionImage: { type: String, default: '' },
  complaint: { type: String, default: '' },
  patientHistory: { type: String, default: '' },
  warning: { type: String, default: '' },
  elapsed: { type: Number, default: null },
  cloudAvailable: Boolean,
  cloudConfigured: { type: Boolean, default: null },
  cloudAuthorized: { type: Boolean, default: null },
  publication: { type: Object, default: null },
  review: { type: Object, default: null },
  reviewMode: { type: String, default: '' },
  savedReviews: { type: Object, default: () => ({}) },
  pendingMode: { type: String, default: '' },
  reviewStage: { type: String, default: '' },
  reconnectMode: { type: String, default: '' },
});
const emit = defineEmits(['review', 'view-review', 'reconnect']);
const viewLayer = ref('');
const brightness = ref(100);
const contrast = ref(100);
const consent = ref(false);
const selected = ref('');
const cards = ref(null);
const layers = computed(() => [
  {id:'original',label:'原片',src:props.image,description:'上传的胸片'},
  {id:'yolo',label:'YOLO 定位',src:props.heatmap,description:'检测置信度达到 0.30 的区域，仍需人工核对。'},
  {id:'candidate',label:'低置信候选',src:props.candidateImage,description:'置信度 0.15–0.30 的候选区域，需人工确认。'},
  {id:'attention',label:'ResNet 关注图',src:props.attentionImage,description:'Grad-CAM 显示影响分类结果的区域，不代表准确病变位置或边界。'},
].filter(layer => layer.src));
const activeLayer = computed(() => layers.value.find(layer => layer.id === viewLayer.value));
const displayImage = computed(() => activeLayer.value?.src || '');
watch(layers, available => {
  if (!available.some(layer => layer.id === viewLayer.value)) {
    viewLayer.value = ['yolo','candidate','attention','original'].find(id => available.some(layer => layer.id === id)) || '';
  }
}, {immediate:true});
const selectedCard = computed(() => props.evidence.find(card => card.id === selected.value));
const modes = [ {id: 'quick', label: '快速摘要'}, {id: 'deep', label: '三角色会诊'} ];
const cloudNotice = computed(() => {
  if (props.cloudConfigured === false) return '云端未配置，当前可直接查看本地分析。';
  if (props.cloudAuthorized === false) return '本次检查未允许云端分析，请使用本地分析，或由患者在检查进度中选择允许。';
  return props.evidence.length ? '云端未配置或本次不可用，可继续查看本地分析。' : '存档报告可查看和导出。';
});
const modeLabel = computed(() => modes.find(item => item.id === props.reviewMode)?.label || '云端分析');
const canStart = mode => !props.pendingMode && (props.savedReviews[mode] || (!props.reconnectMode && props.cloudAvailable && consent.value));
function modeButtonLabel(mode) {
  if (props.savedReviews[mode.id]) return '查看' + mode.label;
  if (props.reviewMode === mode.id && ['partial','unavailable','interrupted'].includes(props.review?.status)) return '重试' + mode.label;
  return (mode.id === 'deep' ? '启动' : '生成') + mode.label;
}
function selectMode(mode) {
  if (!canStart(mode)) return;
  emit(props.savedReviews[mode] ? 'view-review' : 'review', mode);
}
function referenceLabel(id) {
  const source = props.evidence.find(card => card.id === id);
  return source ? `${id} ${source.title}` : id;
}
const quoteParts = computed(() => {
  const span = selectedCard.value?.span;
  if (!span) return null;
  const text = Array.from(props.complaint);
  return [text.slice(0, span[0]).join(''), text.slice(...span).join(''), text.slice(span[1]).join('')];
});
const reviewState = {
  completed: '分析已完成', partial: '部分结果已保留，可重试', unavailable: '云端暂未返回结果，可重试',
  not_configured: '未配置云端', skipped: '因其他角色未返回，暂未生成汇总',
  interrupted: '复核任务已中断，可重新提交',
};
const progressLabel = {
  summary: '正在生成快速摘要',
  specialists: '影像角色与文本角色正在并行整理证据',
  synthesis: '正在汇总两个角色的结果',
};

async function highlight(id) {
  selectCard(id);
  await nextTick();
  const card = cards.value?.querySelector('[aria-pressed="true"]');
  card?.focus({ preventScroll: true });
  card?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
}
function selectCard(id) {
  selected.value = id;
  const layer = id === 'IA' ? 'attention' : /^C\d+/.test(id) ? 'candidate' : id === 'I2' || /^I[3-9]/.test(id) || /^I\d{2}/.test(id) ? 'yolo' : id === 'I1' ? 'attention' : '';
  if (layers.value.some(item => item.id === layer)) viewLayer.value = layer;
}
</script>

<template>
  <section class="workbench" aria-label="筛查证据工作台">
    <div class="workbench-head">
      <div><h3>本地影像与主诉分析</h3><p>{{ imageInfo ? '原始胸片已由本地 ResNet18 和 YOLO 分析。' : '本次为主诉分析，未执行胸片推理。' }} 点击文本卡可核对主诉原文。</p></div>
      <span v-if="elapsed !== null" class="metric">本地分析 {{ elapsed }} ms</span>
    </div>
    <p class="report-status" role="status">{{ publication ? `正式报告已发布 · 第 ${publication.version} 版` : '当前为 AI 筛查草稿 · 请由医生填写结论并发布正式报告' }}</p>
    <p v-if="warning" class="notice" role="status">{{ warning }}</p>
    <details v-if="patientHistory" class="patient-history"><summary>患者健康史</summary><p>{{ patientHistory }}</p></details>
    <div class="evidence-grid">
      <div class="image-panel">
        <div class="image-controls">
          <strong>影像预览</strong>
          <div v-if="layers.length > 1" class="layer-actions">
            <button v-for="layer in layers" :key="layer.id" type="button" :aria-pressed="viewLayer === layer.id" @click="viewLayer=layer.id">{{ layer.label }}</button>
          </div>
        </div>
        <img v-if="displayImage" :src="displayImage" :style="{filter: `brightness(${brightness}%) contrast(${contrast}%)`}" :alt="activeLayer?.label" />
        <div v-if="displayImage" class="image-controls" style="flex-wrap: wrap; gap: .5rem">
          <label>预览亮度 <input v-model.number="brightness" type="range" min="50" max="150" /></label>
          <label>预览对比度 <input v-model.number="contrast" type="range" min="50" max="150" /></label>
          <button type="button" @click="brightness = contrast = 100">复位</button>
        </div>
        <p v-else class="empty">本次没有可显示的影像</p>
        <small v-if="imageInfo" :title="imageInfo.sha256">已读取 {{ imageInfo.format }} · {{ imageInfo.width }} × {{ imageInfo.height }} · 文件指纹 {{ imageInfo.sha256.slice(0, 12) }}</small>
        <small v-if="activeLayer">{{ activeLayer.description }}</small>
      </div>
      <div ref="cards" class="cards">
        <p v-if="!evidence.length" class="empty">该报告未保存结构化证据。</p>
        <button v-for="card in evidence" :key="card.id" type="button" class="card"
                :aria-pressed="selected === card.id" @click="selectCard(card.id)">
          <span><b>{{ card.title }}</b><span class="card-value">{{ card.value }}</span><small v-if="selected === card.id">{{ card.detail }}</small></span>
        </button>
      </div>
    </div>
    <figure v-if="quoteParts" class="quote">
      <figcaption>主诉原文 · {{ selected }}</figcaption>
      <blockquote>{{ quoteParts[0] }}<mark>{{ quoteParts[1] }}</mark>{{ quoteParts[2] }}</blockquote>
    </figure>
    <section class="cloud-panel" aria-label="可选云端复核">
      <h3>AI 辅助会诊</h3>
      <p class="cloud-description">云端大模型根据本地模型分数、定位结果和症状证据进行分析。原始胸片保留在本地系统。</p>
      <p v-if="!cloudAvailable" class="notice">{{ cloudNotice }}</p>
      <label v-else-if="!savedReviews.quick || !savedReviews.deep" class="consent"><input v-model="consent" type="checkbox" /> 同意发送本次结构化证据进行云端分析（不含原图、姓名或原始主诉）。</label>
      <div v-if="cloudAvailable || savedReviews.quick || savedReviews.deep" class="review-actions">
        <el-button v-for="mode in modes" :key="mode.id" :type="reviewMode === mode.id ? 'primary' : 'default'"
          :aria-pressed="reviewMode === mode.id" :disabled="!canStart(mode.id)" :loading="pendingMode === mode.id" @click="selectMode(mode.id)">
          {{ modeButtonLabel(mode) }}
        </el-button>
      </div>
      <p v-if="pendingMode" role="status">{{ progressLabel[reviewStage] || '正在读取复核进度' }}</p>
      <div v-if="reconnectMode" role="status">
        复核进度连接已断开。<el-button link @click="emit('reconnect')">重新连接</el-button>
      </div>
      <div v-if="review && !pendingMode" class="review-results" aria-live="polite">
        <p><strong>{{ modeLabel }} · {{ reviewState[review.status] || '未完成' }}</strong>
          <span v-if="review.cached"> · 已保存的分析结果</span>
          <span v-else-if="review.calls != null"> · {{ review.calls }} 次云端调用 · {{ review.elapsed_ms }} ms</span>
        </p>
        <article v-for="role in review.results" :key="role.role" class="role-card">
          <h4>{{ role.role }}</h4>
          <template v-if="role.status === 'completed'">
            <div v-if="role.paragraphs?.length">
              <section v-for="(paragraph, index) in role.paragraphs" :key="index" class="review-paragraph">
                <h5>{{ paragraph.title }}</h5><p>{{ paragraph.text }}</p>
                <div class="references"><span>依据</span> <button v-for="id in paragraph.evidence_ids" :key="id" class="reference" type="button" @click="highlight(id)">{{ referenceLabel(id) }}</button></div>
              </section>
            </div>
            <template v-else>
              <p>{{ role.summary }}</p>
              <div class="references"><span>依据</span> <button v-for="id in role.evidence_ids" :key="id" class="reference" type="button" @click="highlight(id)">{{ referenceLabel(id) }}</button></div>
            </template>
            <p class="limitation"><strong>核对重点：</strong>{{ role.limitation }}</p>
          </template>
          <p v-else>{{ reviewState[role.status] || '未完成' }}</p>
        </article>
      </div>
    </section>
  </section>
</template>

<style scoped>
.workbench { color: #173541; }
.workbench h3 { margin: 0 0 .3rem; font-size: 1.2rem; }
.workbench p { margin: .35rem 0 .75rem; }
.report-status { color: #28566a; padding: .55rem .7rem; border-left: 3px solid #4d8aa5; background: #edf6fa; }
.patient-history { margin: .5rem 0 .8rem; padding:.65rem .85rem; border:1px solid #d8e4e8; border-radius:.4rem; }
.patient-history summary { cursor:pointer; font-weight:600; }.patient-history p { white-space:pre-wrap; }
.workbench-head, .image-controls, .review-actions { display: flex; flex-wrap: wrap; justify-content: space-between; gap: .5rem; align-items: center; }
.metric { background: #edf6f6; color: #245761; padding: .35rem .65rem; border-radius: .35rem; font-variant-numeric: tabular-nums; }
.notice { padding: .65rem .85rem; background: #fff6df; color: #664710; border-radius: .35rem; }
.evidence-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: .85rem; }
.image-panel, .quote, .cloud-panel { border: 1px solid #d8e4e8; border-radius: .55rem; padding: .8rem; }
.image-panel img { display: block; width: 100%; max-height: 380px; margin: .75rem 0; object-fit: contain; background: #18262b; border-radius: .25rem; }
.image-panel small, .card small { display: block; color: #4e636b; }
.empty { background: #f0f5f6; text-align: center; padding: 2rem .5rem; }
.cards { display: grid; gap: .45rem; align-content: start; max-height: 415px; overflow: auto; }
.card { display: block; width: 100%; background: #f6fafb; color: inherit; border: 1px solid #d8e4e8; border-radius: .45rem; text-align: left; padding: .5rem .65rem; cursor: pointer; }
.layer-actions { display:flex; flex-wrap:wrap; gap:.3rem; }.layer-actions button { border:1px solid #c1d5dd; background:white; color:#28566a; border-radius:.3rem; padding:.3rem .45rem; cursor:pointer; }.layer-actions button[aria-pressed=true] { background:#1a6a81; color:white; }
.card[aria-pressed="true"] { border-color: #126775; background: #e9f6f6; }
.card-id { font-weight: 700; color: #126775; }
.card-value { display: block; margin: .12rem 0; }
.quote { margin: .7rem 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.quote blockquote { margin: .35rem 0 0; font-size: inherit; }
.cloud-panel { margin-top: .85rem; }
.consent { display: block; margin: .6rem 0; }
.review-actions { justify-content: flex-start; }
.role-card { padding: .6rem .8rem; margin-top: .5rem; background: #f6fafb; border: 1px solid #d8e4e8; border-radius: .4rem; }
.role-card h4 { margin: 0; font-size: 1rem; }
.review-paragraph { border-top: 1px solid #dce8eb; margin-top: .65rem; padding-top: .65rem; }
.review-paragraph h5 { margin: 0; font-size: .95rem; color: #245761; }
.review-paragraph p, .role-card p { line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.references { font-size: .84rem; color: #46646b; }
.limitation { border-top: 1px solid #dce8eb; padding-top: .55rem; margin-top: .6rem; }
.reference { color: #126775; border: 1px solid #aac9cc; background: #fff; border-radius: .3rem; margin: .2rem .3rem .1rem 0; cursor: pointer; }
@media (max-width: 650px) { .evidence-grid { grid-template-columns: 1fr; } }
</style>
