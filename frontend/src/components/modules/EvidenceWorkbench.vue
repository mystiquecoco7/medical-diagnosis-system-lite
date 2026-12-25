<script setup>
import { computed, nextTick, ref, watch } from 'vue';
import MultimodalAlignment from './MultimodalAlignment.vue';
import ScreeningProgress from './ScreeningProgress.vue';

const props = defineProps({
  evidence: { type: Array, required: true },
  alignment: { type: Array, default: () => [] },
  textSummary: { type: String, default: '' },
  modelVersions: { type: Object, default: () => ({}) },
  regionalFusion: { type: Object, default: null },
  localMedgemma: { type: Object, default: null },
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
const selected = ref('');
const cards = ref(null);
const layers = computed(() => [
  {id:'original',label:'原片',src:props.image,description:'上传的胸片'},
  {id:'yolo',label:'YOLO 定位',src:props.heatmap,description:'检测置信度达到 0.30 的区域，仍需人工核对。'},
  {id:'candidate',label:'低置信候选',src:props.candidateImage,description:'置信度 0.15–0.30 的候选区域，需人工确认。'},
  {id:'attention',label:'分类解释图',src:props.attentionImage,description:'Grad-CAM 显示 ResNet18 肺炎分类的粗略关注区域，供排查模型依据。若热区集中在腋下、片边或标记附近，请核对原片和 YOLO 定位。不代表准确病变位置或边界。'},
].filter(layer => layer.src));
const activeLayer = computed(() => layers.value.find(layer => layer.id === viewLayer.value));
const displayImage = computed(() => activeLayer.value?.src || '');
watch(layers, available => {
  if (!available.some(layer => layer.id === viewLayer.value)) {
    viewLayer.value = ['yolo','candidate','original','attention'].find(id => available.some(layer => layer.id === id)) || '';
  }
}, {immediate:true});
const selectedCard = computed(() => props.evidence.find(card => card.id === selected.value));
const selectedRegion = computed(() => {
  const region = selectedCard.value?.region;
  if (!region || !props.imageInfo?.width || !props.imageInfo?.height) return null;
  const expectedLayer = selected.value.startsWith('C') ? 'candidate' : 'yolo';
  return viewLayer.value === expectedLayer || viewLayer.value === 'original' ? region : null;
});
const regions = computed(() => props.evidence.filter(card => card.region));
const regionGroups = computed(() => {
  const counts = new Map();
  for (const card of regions.value) {
    const label = card.region.class_label || card.region.class_name || '定位区域';
    const group = counts.get(label) || {label, regular: 0, candidate: 0, first: card.id};
    if (card.id.startsWith('C')) group.candidate++;
    else { group.regular++; group.first = card.id; }
    counts.set(label, group);
  }
  return [...counts.values()];
});
const modes = [ {id: 'quick', label: '快速摘要'}, {id: 'deep', label: '三角色会诊'} ];
const cloudNotice = computed(() => {
  if (props.cloudConfigured === false) return '云端未配置，当前可直接查看本地分析。';
  if (props.cloudAuthorized === false) return '当前医师无权限对这份报告发起会诊。';
  return props.evidence.length ? '云端未配置或本次不可用，可继续查看本地分析。' : '存档报告可查看和导出。';
});
const modeLabel = computed(() => modes.find(item => item.id === props.reviewMode)?.label || '云端分析');
const hasMedgemmaEvidence = computed(() => props.evidence.some(card => card.id === 'MG1'));
const highestFusionScore = computed(() => props.regionalFusion?.scores?.reduce(
  (highest, finding) => !highest || finding.score > highest.score ? finding : highest, null));
const localizedFindings = computed(() => regionGroups.value.filter(group => group.regular).map(group => group.label));
function needsUpdatedDraft(mode) {
  const saved = props.savedReviews[mode];
  return props.cloudAvailable && saved && ((hasMedgemmaEvidence.value && !saved.medgemma_included) ||
    (mode === 'deep' && !saved.patient_draft_version));
}
const canView = mode => props.savedReviews[mode] && !needsUpdatedDraft(mode);
const canStart = mode => !props.pendingMode && (canView(mode) || (!props.reconnectMode && props.cloudAvailable));
function modeButtonLabel(mode) {
  if (needsUpdatedDraft(mode.id)) return '重新生成' + mode.label;
  if (props.savedReviews[mode.id]) return '查看' + mode.label;
  if (props.reviewMode === mode.id && ['partial','unavailable','interrupted'].includes(props.review?.status)) return '重试' + mode.label;
  return (mode.id === 'deep' ? '启动' : '生成') + mode.label;
}
function selectMode(mode) {
  if (!canStart(mode)) return;
  emit(canView(mode) ? 'view-review' : 'review', mode);
}
function referenceLabel(id) {
  const source = props.evidence.find(card => card.id === id);
  return source ? `${id} ${source.title}` : id;
}
const quoteParts = computed(() => {
  const span = selectedCard.value?.span;
  if (!span) return null;
  const text = Array.from(selectedCard.value?.source === 'history' ? props.patientHistory : props.complaint);
  return [text.slice(0, span[0]).join(''), text.slice(...span).join(''), text.slice(span[1]).join('')];
});
const reviewState = {
  completed: '分析已完成', partial: '部分结果已保留，可重试', unavailable: '云端暂未返回结果，可重试',
  not_configured: '未配置云端', skipped: '因其他角色未返回，暂未生成汇总',
  interrupted: '复核任务已中断，可重新提交',
};
const progressLabel = {
  queue: '正在启动云端会诊',
  summary: '正在生成快速摘要',
  specialists: '正在并行复核影像与主诉',
  synthesis: '正在综合证据并拟定诊疗建议',
  save: '正在保存会诊结果',
};
const reviewSteps = computed(() => props.pendingMode === 'deep' ?
  [['specialists', '影像与主诉复核'], ['synthesis', '跨模态证据汇总'], ['save', '会诊草稿保存']] :
  [['summary', '生成快速摘要'], ['save', '保存摘要']]);
const reviewProgressIndex = computed(() => reviewSteps.value.findIndex(step => step[0] === props.reviewStage));
const medgemmaStatus = { skipped: '本次未启用', unavailable: '本机未配置复核权重或运行程序', busy: '本机已有复核任务', timeout: '本地复核超时', failed: '本地复核未取得结果' };

async function highlight(id) {
  selectCard(id);
  await nextTick();
  const card = cards.value?.querySelector('[aria-pressed="true"]');
  card?.focus({ preventScroll: true });
  card?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
}
function selectCard(id) {
  selected.value = id;
  const layer = id === 'IA' ? 'attention' : /^C\d+/.test(id) ? 'candidate' : id === 'I2' || /^I[3-9]/.test(id) || /^I\d{2}/.test(id) ? 'yolo' : '';
  if (layers.value.some(item => item.id === layer)) viewLayer.value = layer;
}
</script>

<template>
  <section class="workbench" aria-label="筛查证据工作台">
    <div class="workbench-head">
      <div><h3>多模态证据复核</h3><p>{{ imageInfo ? '选择异常类别或证据卡，可定位对应区域、对照原片。' : '本次为主诉分析，未执行胸片推理。' }} 点击文本卡可核对主诉原文。</p></div>
      <span v-if="elapsed !== null" class="metric">本地分析 {{ elapsed }} ms</span>
    </div>
    <p class="report-status" role="status">{{ publication ? `正式报告已发布 · 第 ${publication.version} 版` : '当前为 AI 筛查草稿 · 请由医生填写结论并发布正式报告' }}</p>
    <p v-if="warning" class="notice" role="status">{{ warning }}</p>
    <section v-if="regionalFusion && regionalFusion.status !== 'skipped'" class="fusion-panel" aria-label="自研多模态融合结果">
      <h3>九类异常评分</h3>
      <template v-if="regionalFusion.status === 'completed'">
        <dl class="fusion-inputs">
          <div><dt>全局网格</dt><dd>49</dd></div>
          <div><dt>ROI 区域</dt><dd>{{ regionalFusion.roi_count }}</dd></div>
          <div><dt>主诉线索</dt><dd>{{ regionalFusion.complaint_tokens }}</dd></div>
        </dl>
        <p v-if="!regionalFusion.roi_count || !regionalFusion.complaint_tokens">
          {{ !regionalFusion.roi_count ? '无可用定位框，使用整图特征。' : '' }}
          {{ !regionalFusion.complaint_tokens ? '没有识别到可编码的主诉线索，本次分数由影像支路给出。' : '' }}
        </p>
        <p class="score-guide" v-if="regionalFusion.scores.some(finding => finding.image_score != null)"><i aria-hidden="true" /> 刻线为影像基线，蓝色条为融合分数。分数供医师复核。</p>
        <p v-else class="score-guide">分数供医师复核。</p>
        <p v-if="highestFusionScore" class="score-guide">
          融合分数最高为 <strong>{{ highestFusionScore.label }} {{ highestFusionScore.score.toFixed(3) }}</strong>。
          YOLO 正式定位：{{ localizedFindings.length ? localizedFindings.join('、') : '本次无框' }}。
        </p>
        <ul class="fusion-scores">
          <li v-for="finding in regionalFusion.scores" :key="finding.class">
            <strong>{{ finding.label }}</strong><span class="final-score">{{ finding.score.toFixed(3) }}</span>
            <div class="score-track" aria-hidden="true">
              <i :style="{ width: `${finding.score * 100}%` }" />
              <i v-if="finding.image_score != null" class="score-baseline" :style="{ left: `${finding.image_score * 100}%` }" />
            </div>
            <div v-if="finding.image_score != null" class="score-breakdown">
              <small>影像基线 {{ finding.image_score.toFixed(3) }}</small>
              <small>主诉修正 <b>{{ finding.complaint_delta >= 0 ? '+' : '' }}{{ finding.complaint_delta.toFixed(3) }}</b></small>
            </div>
          </li>
        </ul>
      </template>
      <p v-else>本次未取得融合分数，可继续核对独立定位与主诉证据。</p>
    </section>
    <details v-if="localMedgemma && localMedgemma.status !== 'skipped'" class="fusion-panel local-medgemma">
      <summary><strong>本地 MedGemma 影像描述</strong></summary>
      <template v-if="localMedgemma.status === 'completed'">
        <p>{{ hasMedgemmaEvidence ? '医师发起会诊时会自动带入本次影像线索。' : '本次未提取到可用于会诊的结构化影像线索。' }}</p>
        <p class="local-review-text">{{ localMedgemma.text }}</p>
      </template>
      <p v-else>{{ medgemmaStatus[localMedgemma.status] || '本地复核不可用' }}。</p>
    </details>
    <p v-if="imageInfo && modelVersions.yolo_model" class="model-info">
      定位模型 {{ modelVersions.yolo_model }} · 覆盖 {{ Object.keys(modelVersions.yolo_classes || {}).length }} 类异常
    </p>
    <details v-if="patientHistory" class="patient-history"><summary>患者健康史</summary><p>{{ patientHistory }}</p></details>
    <div v-if="textSummary" class="text-summary">
      <strong>主诉与病程摘要</strong><p>{{ textSummary }}</p>
    </div>
    <MultimodalAlignment :rows="alignment" interactive @reference="highlight" />
    <div v-if="!alignment.length && regionGroups.length" class="region-groups" aria-label="异常类别汇总">
      <button v-for="group in regionGroups" :key="group.label" type="button" @click="highlight(group.first)">
        {{ group.label }} · {{ group.regular }} 处定位<span v-if="group.candidate"> / {{ group.candidate }} 处候选</span>
      </button>
    </div>
    <div class="evidence-grid">
      <div class="image-panel">
        <div class="image-controls">
          <strong>影像预览</strong>
          <div v-if="layers.length > 1" class="layer-actions">
            <button v-for="layer in layers" :key="layer.id" type="button" :aria-pressed="viewLayer === layer.id" @click="viewLayer=layer.id">{{ layer.label }}</button>
          </div>
        </div>
        <svg v-if="displayImage && selectedRegion" class="region-preview" :viewBox="`0 0 ${imageInfo.width} ${imageInfo.height}`" :aria-label="selectedCard.title" role="img">
          <image :href="displayImage" :width="imageInfo.width" :height="imageInfo.height" :style="{filter: `brightness(${brightness}%) contrast(${contrast}%)`}" />
          <rect :x="selectedRegion.x1" :y="selectedRegion.y1" :width="selectedRegion.x2-selectedRegion.x1" :height="selectedRegion.y2-selectedRegion.y1" fill="none" stroke="#00eaff" stroke-width="3" vector-effect="non-scaling-stroke" />
        </svg>
        <img v-else-if="displayImage" :src="displayImage" :style="{filter: `brightness(${brightness}%) contrast(${contrast}%)`}" :alt="activeLayer?.label" />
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
          <span><b>{{ card.title }}</b><span class="card-value">{{ card.region ? `置信分数 ${(card.region.confidence * 100).toFixed(1)}%` : card.value }}</span><small v-if="selected === card.id">{{ card.region ? card.value + ' · ' : '' }}{{ card.detail }}</small></span>
        </button>
      </div>
    </div>
    <figure v-if="quoteParts" class="quote">
      <figcaption>{{ selectedCard?.source === 'history' ? '健康史原文' : '主诉原文' }} · {{ selected }}</figcaption>
      <blockquote>{{ quoteParts[0] }}<mark>{{ quoteParts[1] }}</mark>{{ quoteParts[2] }}</blockquote>
    </figure>
    <section class="cloud-panel" aria-label="可选云端复核">
      <h3>AI 辅助会诊</h3>
      <p class="cloud-description">点击生成摘要或启动会诊时，系统会发送结构化影像线索、模型分数和症状及病史线索。原片、姓名、原始主诉和完整读片草稿保留在本机。</p>
      <p v-if="!cloudAvailable" class="notice">{{ cloudNotice }}</p>
      <div v-if="cloudAvailable || savedReviews.quick || savedReviews.deep" class="review-actions">
        <el-button v-for="mode in modes" :key="mode.id" :type="reviewMode === mode.id ? 'primary' : 'default'"
          :aria-pressed="reviewMode === mode.id" :disabled="!canStart(mode.id)" :loading="pendingMode === mode.id" @click="selectMode(mode.id)">
          {{ modeButtonLabel(mode) }}
        </el-button>
      </div>
      <ScreeningProgress v-if="pendingMode"
        :heading="pendingMode === 'deep' ? '三角色会诊' : '快速摘要'" busy
        :label="progressLabel[reviewStage] || '正在读取复核进度'"
        :steps="reviewSteps.map(step => step[1])" :active="reviewProgressIndex" progress-label="已完成的会诊阶段" />
      <div v-if="reconnectMode" role="status">
        复核进度连接已断开。<el-button link @click="emit('reconnect')">重新连接</el-button>
      </div>
      <div v-if="review && !pendingMode" class="review-results" aria-live="polite">
        <p><strong>{{ modeLabel }} · {{ reviewState[review.status] || '未完成' }}</strong>
          <span v-if="review.medgemma_included"> · 已纳入 MedGemma 影像线索</span>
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
.model-info { color:#536772; font-size:.85rem; }
.text-summary { margin:.7rem 0; padding:.65rem .8rem; background:#f3f8fa; border-radius:.4rem; }
.text-summary p { white-space:pre-wrap; overflow-wrap:anywhere; }
.workbench h3 { margin: 0 0 .3rem; font-size: 1.2rem; }
.workbench p { margin: .35rem 0 .75rem; }
.report-status { color: #28566a; padding: .55rem .7rem; border-left: 3px solid #4d8aa5; background: #edf6fa; }
.fusion-panel { margin:.95rem 0; padding:1rem; border:1px solid #c4dce9; border-radius:.85rem; background:linear-gradient(140deg,#eaf5fb,#f8fcfd 65%); }
.fusion-panel summary { cursor:pointer; }
.fusion-inputs { display:flex; flex-wrap:wrap; gap:.55rem; margin:.75rem 0 .65rem; }
.fusion-inputs div { display:flex; align-items:center; gap:.55rem; padding:.2rem .58rem; border-radius:.46rem; background:#fff; border:1px solid #d3e7ee; }
.fusion-inputs dt { color:#36576d; font-size:.8rem; }
.fusion-inputs dd { margin:0; color:#12486a; font:700 1.12rem/1.35 system-ui,sans-serif; font-variant-numeric:tabular-nums; }
.score-guide { font-size:.8rem; color:#496576; }
.score-guide i { display:inline-block; margin:0 .15rem; height:.69rem; width:2px; border-radius:1px; background:#173b57; vertical-align:baseline; }
.fusion-scores { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:.55rem; margin:.65rem 0 0; padding:0; list-style:none; }
.fusion-scores li { display:grid; grid-template-columns:1fr auto; align-items:center; gap:.5rem; padding:.6rem .72rem; border:1px solid #d7e8ee; border-radius:.57rem; background:white; }
.final-score { color:#20577b; font:650 1.18rem/1.2 system-ui,sans-serif; font-variant-numeric:tabular-nums; }
.score-track { grid-column:span 2; position:relative; height:5px; border-radius:20px; background:#e4eff5; }
.score-track i { display:block; height:100%; border-radius:20px; background:linear-gradient(90deg,#3a8fcb,#38b5bb); }
.score-track .score-baseline { position:absolute; width:2px; height:9px; top:-2px; transform:translateX(-50%); background:#173b57; }
.score-breakdown { grid-column:span 2; display:flex; flex-wrap:wrap; justify-content:space-between; gap:.15rem .6rem; color:#526976; font-variant-numeric:tabular-nums; }
.score-breakdown b { color:#1f5878; }
.local-review-text { white-space:pre-wrap; overflow-wrap:anywhere; }
.patient-history { margin: .5rem 0 .8rem; padding:.65rem .85rem; border:1px solid #d8e4e8; border-radius:.4rem; }
.patient-history summary { cursor:pointer; font-weight:600; }.patient-history p { white-space:pre-wrap; }
.workbench-head, .image-controls, .review-actions { display: flex; flex-wrap: wrap; justify-content: space-between; gap: .5rem; align-items: center; }
.metric { background: #edf6f6; color: #245761; padding: .35rem .65rem; border-radius: .35rem; font-variant-numeric: tabular-nums; }
.notice { padding: .65rem .85rem; background: #fff6df; color: #664710; border-radius: .35rem; }
.evidence-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: .85rem; }
.image-panel, .quote, .cloud-panel { border: 1px solid #d8e4e8; border-radius: .55rem; padding: .8rem; }
.image-panel img { display: block; width: 100%; max-height: 380px; margin: .75rem 0; object-fit: contain; background: #18262b; border-radius: .25rem; }
.region-preview { display: block; width: 100%; height: 380px; margin: .75rem 0; background: #18262b; border-radius: .25rem; }
.region-groups { display: flex; flex-wrap: wrap; gap: .45rem; margin: .8rem 0; }
.region-groups button { padding: .45rem .7rem; color: #126775; background: #e9f6f6; border: 1px solid #b9dce0; border-radius: .35rem; cursor: pointer; }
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
.review-actions { justify-content: flex-start; }
.role-card { padding: .6rem .8rem; margin-top: .5rem; background: #f6fafb; border: 1px solid #d8e4e8; border-radius: .4rem; }
.role-card h4 { margin: 0; font-size: 1rem; }
.review-paragraph { border-top: 1px solid #dce8eb; margin-top: .65rem; padding-top: .65rem; }
.review-paragraph h5 { margin: 0; font-size: .95rem; color: #245761; }
.review-paragraph p, .role-card p { line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.references { font-size: .84rem; color: #46646b; }
.limitation { border-top: 1px solid #dce8eb; padding-top: .55rem; margin-top: .6rem; }
.reference { color: #126775; border: 1px solid #aac9cc; background: #fff; border-radius: .3rem; margin: .2rem .3rem .1rem 0; cursor: pointer; }
@media (max-width: 650px) { .evidence-grid { grid-template-columns: 1fr; } .fusion-scores { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media (max-width: 410px) { .fusion-scores { grid-template-columns:1fr; } }
</style>
