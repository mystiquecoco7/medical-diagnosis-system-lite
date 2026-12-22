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
});
