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

  it('requires consent before emitting a new review event', async () => {
    const view = render({cloudAvailable: true});
    const deep = view.findAll('.review-actions button')[1];
    expect(deep.element.disabled).toBe(true);
    await view.get('.consent input').setValue(true);
    await deep.trigger('click');
    expect(view.emitted('review')).toEqual([['deep']]);
  });

  it('uses one button per mode and switches saved reviews without a new cloud call', async () => {
    const quick = {status:'completed', results: [{role:'快速摘要',status:'completed',summary:'摘要',limitation:'核对体温',evidence_ids:['T1']}]};
    const deep = {status:'completed', results: [{role:'文本角色',status:'completed',limitation:'核对原文', paragraphs:[{title:'症状说明',text:'主诉否认发热。',evidence_ids:['T1']}]}]};
    const view = render({cloudAvailable:true, savedReviews:{quick,deep}, review:deep, reviewMode:'deep'});
    const buttons = view.findAll('.review-actions button');
    expect(buttons.map(button => button.text())).toEqual(['查看快速摘要','查看三角色会诊']);
    expect(view.text()).toContain('三角色会诊 · 分析已完成');
    expect(view.get('.review-paragraph').text()).toContain('T1 发热');
    await view.get('.review-paragraph .reference').trigger('click');
    expect(view.get('mark').text()).toBe('发热');
    await buttons[0].trigger('click');
    expect(view.emitted('view-review')).toEqual([['quick']]);
    expect(view.emitted('review')).toBeUndefined();
    await view.setProps({pendingMode:'quick'});
    expect(view.findAll('.review-actions button').every(button => button.element.disabled)).toBe(true);
    expect(view.find('.review-results').exists()).toBe(false);
  });
});
