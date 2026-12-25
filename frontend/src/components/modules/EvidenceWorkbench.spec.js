import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';
import EvidenceWorkbench from './EvidenceWorkbench.vue';

const evidence = [{ id: 'T1', kind: 'text', title: '发热', value: '疑似否认', detail: '请复核', span: [3, 5] }];

function render(props = {}) {
  return mount(EvidenceWorkbench, {
    props: { evidence, complaint: '🙋否认发热', ...props },
    global: { stubs: { ElButton: { template: '<button><slot /></button>' } } },
  });
}

describe('evidence workbench', () => {
  it('keeps the local evidence available offline and highlights the original text', async () => {
    const view = render();
    expect(view.text()).toContain('云端未配置');
    expect(view.find('.review-actions').exists()).toBe(false);
    await view.get('.card').trigger('click');
    expect(view.get('mark').text()).toBe('发热');
  });

  it('renders multi-category alignment with clickable original evidence', async () => {
    const alignment = [{ class_name:'Pneumothorax', label:'气胸', regular_count:1, candidate_count:0,
      max_confidence:0.8, text_status:'未明确提及', context_terms:['发热'],
      relation:'影像提示，主诉含相关复核线索', evidence_ids:['T1'] }];
    const view = render({alignment, textSummary:'否认发热'});
    expect(view.get('table').text()).toContain('气胸');
    expect(view.get('table').text()).toContain('80.0%');
    await view.get('table button').trigger('click');
    expect(view.get('mark').text()).toBe('发热');
  });

  it('starts a review directly when the treating doctor clicks the review button', async () => {
    const view = render({cloudAvailable: true});
    const deep = view.findAll('.review-actions button')[1];
    expect(deep.element.disabled).toBe(false);
    expect(view.find('input[type="checkbox"]').exists()).toBe(false);
    await deep.trigger('click');
    expect(view.emitted('review')).toEqual([['deep']]);
  });

  it('allows an authorized refresh with MedGemma without opening its local draft', async () => {
    const source = {id:'MG1', kind:'image', title:'MedGemma · 本地影像描述', value:'肺实变（提示）'};
    const view = render({cloudAvailable:true, evidence:[...evidence, source],
      savedReviews:{deep:{status:'completed'}}, localMedgemma:{status:'completed',text:'Local draft'}});
    const pending = view.findAll('.review-actions button')[1];
    expect(pending.text()).toBe('重新生成三角色会诊');
    expect(pending.element.disabled).toBe(false);
    expect(view.get('.local-medgemma').element.open).toBe(false);
    await pending.trigger('click');
    expect(view.emitted('review')).toEqual([['deep']]);
    await view.setProps({savedReviews:{deep:{status:'completed', medgemma_included:true, patient_draft_version:1}}});
    expect(view.findAll('.review-actions button')[1].text()).toBe('查看三角色会诊');
  });

  it('uses one button per mode and switches saved reviews without a new cloud call', async () => {
    const quick = {status:'completed', results: [{role:'快速摘要',status:'completed',summary:'摘要',limitation:'核对体温',evidence_ids:['T1']}]};
    const deep = {status:'completed', patient_draft_version:1, results: [{role:'主诉与病程梳理',status:'completed',limitation:'核对原文', paragraphs:[{title:'症状说明',text:'主诉否认发热。',evidence_ids:['T1']}]}]};
    const view = render({cloudAvailable:true, savedReviews:{quick,deep}, review:deep, reviewMode:'deep'});
    const buttons = view.findAll('.review-actions button');
    expect(buttons.map(button => button.text())).toEqual(['查看快速摘要','查看三角色会诊']);
    expect(view.find('[role="progressbar"]').exists()).toBe(false);
    expect(view.text()).toContain('三角色会诊 · 分析已完成');
    expect(view.get('.review-paragraph').text()).toContain('T1 发热');
    await view.get('.review-paragraph .reference').trigger('click');
    expect(view.get('mark').text()).toBe('发热');
    await buttons[0].trigger('click');
    expect(view.emitted('view-review')).toEqual([['quick']]);
    expect(view.emitted('review')).toBeUndefined();
    await view.setProps({pendingMode:'deep', reviewStage:'synthesis'});
    expect(view.findAll('.review-actions button').every(button => button.element.disabled)).toBe(true);
    expect(view.find('.review-results').exists()).toBe(false);
    expect(view.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('1');
    expect(view.get('.screening-progress').text()).toContain('跨模态证据汇总');
    await view.setProps({pendingMode:'', reviewStage:''});
    expect(view.find('[role="progressbar"]').exists()).toBe(false);
    expect(view.find('.review-results').exists()).toBe(true);
  });

  it('shows candidate and classifier attention as distinct image layers', async () => {
    const view = render({image:'data:image/png;base64,original',candidateImage:'data:image/png;base64,candidate',attentionImage:'data:image/png;base64,attention'});
    expect(view.get('img').attributes('alt')).toBe('低置信候选');
    await view.findAll('.layer-actions button').find(button=>button.text()==='分类解释图').trigger('click');
    expect(view.get('img').attributes('src')).toContain('attention');
    expect(view.text()).toContain('不代表准确病变位置或边界');
  });

  it('opens the original image when classifier attention is the only overlay', async () => {
    const view = render({image:'data:image/png;base64,original', attentionImage:'data:image/png;base64,attention',
      regionalFusion:{status:'completed', roi_count:0, complaint_tokens:0, scores:[{class:'Atelectasis',label:'肺不张',score:0.4,image_score:0.4,complaint_delta:0}]}});
    expect(view.get('img').attributes('alt')).toBe('原片');
    expect(view.find('[role="progressbar"]').exists()).toBe(false);
    expect(view.get('.fusion-panel').text()).toContain('本次分数由影像支路给出');
    expect(view.get('.fusion-scores .final-score').text()).toBe('0.400');
    expect(view.get('.score-breakdown').text()).toContain('主诉修正 +0.000');
  });
});
