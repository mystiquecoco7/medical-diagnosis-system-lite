<script setup>
import { computed, nextTick, ref } from 'vue';

const props = defineProps({
  evidence: { type: Array, required: true },
  image: { type: String, default: '' },
  imageInfo: { type: Object, default: null },
  heatmap: { type: String, default: '' },
  complaint: { type: String, default: '' },
  warning: { type: String, default: '' },
  elapsed: { type: Number, default: null },
  cloudAvailable: Boolean,
  review: { type: Object, default: null },
  reviewMode: { type: String, default: '' },
  savedReviews: { type: Object, default: () => ({}) },
  pendingMode: { type: String, default: '' },
  reviewStage: { type: String, default: '' },
  reconnectMode: { type: String, default: '' },
});
const emit = defineEmits(['review', 'view-review', 'reconnect']);
const overlay = ref(false);
const brightness = ref(100);
const contrast = ref(100);
const consent = ref(false);
const selected = ref('');
const cards = ref(null);
const displayImage = computed(() => overlay.value && props.heatmap ? props.heatmap : props.image);
const selectedCard = computed(() => props.evidence.find(card => card.id === selected.value));
const quoteParts = computed(() => {
  const span = selectedCard.value?.span;
  if (!span) return null;
  const text = Array.from(props.complaint);
  return [text.slice(0, span[0]).join(''), text.slice(...span).join(''), text.slice(span[1]).join('')];
});
const reviewState = {
  completed: '已生成', partial: '部分角色未返回', unavailable: '云端未返回可用结果',
  not_configured: '未配置云端', skipped: '未执行',
  interrupted: '复核任务已中断，可重新提交',
};
const progressLabel = {
  summary: '正在生成快速摘要',
  specialists: '影像角色与文本角色正在并行整理证据',
  synthesis: '正在汇总两个角色的结果',
};

async function highlight(id) {
  selected.value = id;
  await nextTick();
  const card = cards.value?.querySelector('[aria-pressed="true"]');
  card?.focus({ preventScroll: true });
  card?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}
</script>

<template>
  <section class="workbench" aria-label="筛查证据工作台">
    <div class="workbench-head">
      <div><h3>本地证据</h3><p>点击文本卡可核对主诉来源。</p></div>
      <span v-if="elapsed !== null" class="metric">本地分析 {{ elapsed }} ms</span>
    </div>
    <p v-if="warning" class="notice" role="status">{{ warning }}</p>
    <div class="evidence-grid">
      <div class="image-panel">
        <div class="image-controls">
          <strong>影像预览</strong>
          <label v-if="heatmap && image"><input v-model="overlay" type="checkbox" /> 显示 YOLO 区域图</label>
        </div>
        <img v-if="displayImage || heatmap" :src="displayImage || heatmap" :style="{filter: `brightness(${brightness}%) contrast(${contrast}%)`}" :alt="overlay || !image ? 'YOLO 待复核区域图' : '本次上传的原始影像'" />
        <div v-if="displayImage || heatmap" class="image-controls" style="flex-wrap: wrap; gap: .5rem">
          <label>预览亮度 <input v-model.number="brightness" type="range" min="50" max="150" /></label>
          <label>预览对比度 <input v-model.number="contrast" type="range" min="50" max="150" /></label>
          <button type="button" @click="brightness = contrast = 100">复位</button>
        </div>
        <p v-else class="empty">本次没有可显示的影像</p>
        <small v-if="imageInfo" :title="imageInfo.sha256">已读取 {{ imageInfo.format }} · {{ imageInfo.width }} × {{ imageInfo.height }} · 文件指纹 {{ imageInfo.sha256.slice(0, 12) }}</small>
        <small v-if="image">上传的影像预览 · 胸片筛查模型</small>
      </div>
      <div ref="cards" class="cards">
        <p v-if="!evidence.length" class="empty">该报告未保存结构化证据。</p>
        <button v-for="card in evidence" :key="card.id" type="button" class="card"
                :aria-pressed="selected === card.id" @click="selected = card.id">
          <span class="card-id">{{ card.id }}</span>
          <span><b>{{ card.title }}</b><span class="card-value">{{ card.value }}</span><small>{{ card.detail }}</small></span>
        </button>
      </div>
    </div>
    <figure v-if="quoteParts" class="quote">
      <figcaption>主诉原文 · {{ selected }}</figcaption>
      <blockquote>{{ quoteParts[0] }}<mark>{{ quoteParts[1] }}</mark>{{ quoteParts[2] }}</blockquote>
    </figure>
    <section class="cloud-panel" aria-label="可选云端复核">
      <h3>云端复核</h3>
      <p v-if="!cloudAvailable" class="notice">{{ evidence.length ? '云端未配置或本次未获授权，可离线查看及导出。' : '存档报告可查看和导出。' }}</p>
      <template v-else>
        <label class="consent"><input v-model="consent" type="checkbox" /> 允许发送模型分数、定位状态和提取的关键词，不发送原图、姓名或原始主诉。</label>
        <div class="review-actions">
          <el-button :disabled="!consent || !!pendingMode" :loading="pendingMode === 'quick'" @click="emit('review', 'quick')">生成快速摘要</el-button>
          <el-button type="primary" :disabled="!consent || !!pendingMode" :loading="pendingMode === 'deep'" @click="emit('review', 'deep')">启动三角色会诊</el-button>
        </div>
      </template>
      <p v-if="pendingMode" role="status">{{ progressLabel[reviewStage] || '正在读取复核进度' }}</p>
      <div v-if="reconnectMode" role="status">
        复核进度连接已断开。<el-button link @click="emit('reconnect')">重新连接</el-button>
      </div>
      <div v-if="savedReviews.quick && savedReviews.deep" class="review-actions">
        <el-button :type="reviewMode === 'quick' ? 'primary' : ''" :aria-pressed="reviewMode === 'quick'" @click="emit('view-review', 'quick')">查看快速摘要</el-button>
        <el-button :type="reviewMode === 'deep' ? 'primary' : ''" :aria-pressed="reviewMode === 'deep'" @click="emit('view-review', 'deep')">查看三角色会诊</el-button>
      </div>
      <div v-if="review" class="review-results" aria-live="polite">
        <p><strong>{{ reviewState[review.status] || '未完成' }}</strong>
          <span v-if="review.cached"> · 已有摘要，本次无新请求</span>
          <span v-else-if="review.calls != null"> · {{ review.calls }} 次云端调用 · {{ review.elapsed_ms }} ms</span>
        </p>
        <article v-for="role in review.results" :key="role.role" class="role-card">
          <h4>{{ role.role }}</h4>
          <template v-if="role.status === 'completed'">
            <p>{{ role.summary }}</p>
            <p><strong>待复核：</strong>{{ role.limitation }}</p>
            <button v-for="id in role.evidence_ids" :key="id" class="reference" type="button" @click="highlight(id)">查看 {{ id }}</button>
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
.workbench-head, .image-controls, .review-actions { display: flex; flex-wrap: wrap; justify-content: space-between; gap: .5rem; align-items: center; }
.metric { background: #edf6f6; color: #245761; padding: .35rem .65rem; border-radius: .35rem; font-variant-numeric: tabular-nums; }
.notice { padding: .65rem .85rem; background: #fff6df; color: #664710; border-radius: .35rem; }
.evidence-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: .85rem; }
.image-panel, .quote, .cloud-panel { border: 1px solid #d8e4e8; border-radius: .55rem; padding: .8rem; }
.image-panel img { display: block; width: 100%; max-height: 380px; margin: .75rem 0; object-fit: contain; background: #18262b; border-radius: .25rem; }
.image-panel small, .card small { display: block; color: #4e636b; }
.empty { background: #f0f5f6; text-align: center; padding: 2rem .5rem; }
.cards { display: grid; gap: .45rem; align-content: start; max-height: 415px; overflow: auto; }
.card { display: grid; grid-template-columns: 2.2rem 1fr; gap: .5rem; background: #f6fafb; color: inherit; border: 1px solid #d8e4e8; border-radius: .45rem; text-align: left; padding: .55rem; cursor: pointer; }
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
.reference { color: #126775; border: 1px solid #aac9cc; background: #fff; border-radius: .3rem; margin: .2rem .3rem .1rem 0; cursor: pointer; }
@media (max-width: 650px) { .evidence-grid { grid-template-columns: 1fr; } }
</style>
