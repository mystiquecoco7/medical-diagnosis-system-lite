<script setup>
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { clinicalGet, exportReportPDF, getMedicalRecords } from '@/api/api';
import PatientReportExplanation from './PatientReportExplanation.vue';

const route = useRoute();
const router = useRouter();
const reports = ref([]);
const records = ref([]);
const loading = ref(false);
const error = ref('');
const selectedVersions = ref({});
const groupedReports = computed(() => {
  const groups = new Map();
  for (const report of reports.value) {
    if (!groups.has(report.report_id)) groups.set(report.report_id, []);
    groups.get(report.report_id).push(report);
  }
  return [...groups.values()].map(versions => {
    versions.sort((a,b) => b.version - a.version);
    const latest = versions[0];
    const selected = versions.find(item => item.version === selectedVersions.value[latest.report_id]) || latest;
    return {latest, selected, versions};
  });
});
const recordsWithoutReports = computed(() => {
  const visible = new Set(reports.value.map(report => report.report_id));
  return records.value.filter(row => !visible.has(row.reportId));
});

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const [published, handWritten] = await Promise.all([clinicalGet('published'), getMedicalRecords()]);
    reports.value = published.data.data;
    records.value = handWritten.data.medicalRecords;
  } catch (err) { error.value = err.response?.data?.detail || '无法加载历次病历，请重试。'; }
  finally { loading.value = false; }
}

async function download(report) {
  error.value = '';
  try { await exportReportPDF(report.report_id, report.version); }
  catch (err) { error.value = err.response?.data?.detail || '无法下载报告。'; }
}

onMounted(load);
</script>

<template>
  <main class="patient-history" v-loading="loading">
    <header><h1>历次病历查询</h1><el-button @click="load" :loading="loading">刷新</el-button></header>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <el-empty v-if="!loading && !groupedReports.length && !recordsWithoutReports.length" description="暂无可查看的病历" />
    <details v-for="{latest,selected,versions} in groupedReports" :key="latest.report_id" class="history-card"
      :open="route.query.report === latest.report_id || undefined">
      <summary><span>{{ latest.conclusion || '医师报告' }}</span><small>{{ latest.doctor_name }} · {{ latest.published_at }}</small></summary>
      <div class="history-body">
        <PatientReportExplanation :conclusion="selected.conclusion" :summary="selected.patient_explanation?.summary"
          :directions="selected.patient_explanation?.directions" :advice="selected.advice" />
        <ul v-if="selected.guideline_sources?.length" class="sources">
          <li v-for="source in selected.guideline_sources" :key="source.id"><a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.source }} · {{ source.section }} · {{ source.title }}</a></li>
        </ul>
        <div class="history-actions">
          <label v-if="versions.length > 1">报告版本
            <select v-model.number="selectedVersions[latest.report_id]" :aria-label="`${latest.conclusion || '报告'}的版本`">
              <option v-if="!selectedVersions[latest.report_id]" value="">第 {{ latest.version }} 版（最新）</option>
              <option v-for="version in versions" :key="version.version" :value="version.version">第 {{ version.version }} 版</option>
            </select>
          </label>
          <el-button type="primary" plain @click="download(selected)">下载 PDF</el-button>
        </div>
      </div>
    </details>
    <article v-for="row in recordsWithoutReports" :key="row.medrecId" class="history-card written-record">
      <div><strong>{{ row.medrecAbstract || '医师病历' }}</strong><small>{{ row.doctorName }} · {{ new Date(row.medrecCreateTime * 1000).toLocaleString('zh-CN') }}</small></div>
      <el-button type="primary" link @click="router.push({name:'MedicalRecordInner',query:{medrecId:row.medrecId}})">查看详情</el-button>
    </article>
  </main>
</template>

<style scoped>
.patient-history { flex:1; min-width:0; overflow:auto; background:var(--mm-background,#f0f8f3); color:var(--mm-ink,#19392d); padding:var(--mm-gutter,1rem); font-family:system-ui,sans-serif; }
header,.written-record,.history-actions { display:flex; justify-content:space-between; align-items:center; gap:.75rem; }
header h1 { font-size:1.8rem; margin:0 0 1rem; }
.history-card { background:#fff; border:1px solid var(--mm-border,#d3e7db); padding:1rem 1.25rem; border-radius:var(--mm-radius,12px); margin-bottom:.65rem; overflow-wrap:anywhere; }
summary { cursor:pointer; font-weight:700; } summary small { display:inline-block; margin-left:1rem; }
.written-record small { display:block; } small { color:var(--mm-muted,#496b5d); font-size:.85rem; font-weight:400; }
.history-body { padding-top:1rem; } .history-actions { justify-content:flex-end; flex-wrap:wrap; margin-top:.85rem; }
.history-actions select { padding:.4rem; background:#fff; color:inherit; border:1px solid var(--mm-border,#c6dfcf); border-radius:.3rem; }
.sources { padding-left:1.1rem; } .error { color:#a42d3b; }
</style>
