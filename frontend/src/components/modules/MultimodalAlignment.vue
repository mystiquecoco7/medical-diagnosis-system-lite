<script setup>
defineProps({
  rows: {type: Array, default: () => []},
  interactive: Boolean,
});
const emit = defineEmits(['reference']);
const percent = value => value == null ? '—' : (value * 100).toFixed(1) + '%';
</script>

<template>
  <section v-if="rows.length" class="alignment" aria-label="逐类图文证据对照">
    <h3>逐类图文证据对照</h3>
    <div class="table-scroll">
      <table>
        <thead>
          <tr><th>异常类别</th><th>影像定位</th><th>主诉与病程</th><th>综合复核</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.class_name">
            <th scope="row">{{ row.label }}</th>
            <td>
              <span v-if="row.regular_count">{{ row.regular_count }} 处 · 最高 {{ percent(row.max_confidence) }}</span>
              <span v-if="row.candidate_count" class="candidate">{{ row.candidate_count }} 处低置信候选 · 最高 {{ percent(row.candidate_max_confidence) }}</span>
              <span v-if="!row.regular_count && !row.candidate_count">暂无对应定位</span>
            </td>
            <td>
              <span>{{ row.text_status }}</span>
              <small v-if="row.context_terms?.length">复核线索 {{ row.context_terms.join('、') }}</small>
              <small v-if="row.qualified_context?.length">{{ row.qualified_context.join('、') }}</small>
            </td>
            <td>
              <span>{{ row.relation }}</span>
              <div v-if="interactive && row.evidence_ids?.length" class="references">
                <button v-for="id in row.evidence_ids" :key="id" type="button"
                  @click="emit('reference', id)">{{ id }}</button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p>定位置信度为检测模型输出，图文线索供医生核对和判断。</p>
  </section>
</template>

<style scoped>
.alignment { margin: .9rem 0; color:#173541; }
.alignment h3 { font-size:1.05rem; margin:0 0 .5rem; }
.table-scroll { overflow-x:auto; border:1px solid #dbe5e9; border-radius:.45rem; }
table { width:100%; border-collapse:collapse; min-width:560px; text-align:left; font-size:.9rem; line-height:1.55; }
thead { background:#edf5f8; color:#28566a; }
th, td { padding:.65rem .7rem; border-bottom:1px solid #e1eaed; vertical-align:top; }
tbody tr:last-child > * { border-bottom:none; }
tbody th { min-width:75px; }
td span, td small { display:block; }
td small { color:#52656c; margin-top:.25rem; }
.candidate { color:#946318; }
.references { display:flex; flex-wrap:wrap; gap:.25rem; margin-top:.35rem; }
.references button { border:1px solid #c2d8df; border-radius:.25rem; background:#eef7fa; color:#216378; padding:.15rem .35rem; cursor:pointer; }
.alignment p { color:#5c6a71; font-size:.8rem; margin:.4rem 0 0; }
</style>
