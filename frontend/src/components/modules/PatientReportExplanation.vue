<script setup>
defineProps({
  conclusion: {type: String, default: ''},
  summary: {type: String, default: ''},
  directions: {type: String, default: ''},
  advice: {type: String, default: ''},
  preview: Boolean,
});
</script>

<template>
  <article class="patient-explanation" aria-label="患者诊疗说明">
    <header><h3>患者诊疗说明</h3><span v-if="preview">预览</span></header>
    <section>
      <h4>医生的结论</h4><p>{{ conclusion || '待医师填写' }}</p>
    </section>
    <section v-if="summary || preview">
      <h4>本次检查说明</h4><p>{{ summary || '在编辑区说明本次检查发现。' }}</p>
    </section>
    <section v-if="directions || preview">
      <h4>可能的方向与待确认事项</h4><p>{{ directions || '在编辑区补充有依据的诊断方向。' }}</p>
    </section>
    <section v-if="advice || preview" class="next-step">
      <h4>接下来怎么办</h4><p>{{ advice || '在编辑区填写复评安排和医师建议。' }}</p>
    </section>
  </article>
</template>

<style scoped>
.patient-explanation { min-width:0; color:var(--mm-ink,#18354a); background:#fff; border:1px solid var(--mm-border,#cedfeb); border-radius:.95rem; overflow:hidden; font:400 1rem/1.7 system-ui,sans-serif; }
.patient-explanation header { display:flex; justify-content:space-between; gap:.75rem; align-items:center; background:var(--mm-accent-light,#eef7fb); padding:1rem 1.2rem; }
.patient-explanation h3 { font-size:1.22rem; margin:0; }
.patient-explanation header span { color:var(--mm-accent,#1e5e78); font-size:.8rem; }
.patient-explanation section { padding:.9rem 1.2rem; border-top:1px solid #e6eef3; }
.patient-explanation h4 { font-size:1.05rem; color:var(--mm-accent,#105778); margin:0 0 .3rem; }
.patient-explanation p { margin:0; white-space:pre-wrap; overflow-wrap:anywhere; }
.next-step { background:#f5fbfa; }
</style>
