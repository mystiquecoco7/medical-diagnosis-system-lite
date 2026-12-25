import { flushPromises, mount } from '@vue/test-utils';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PatientChecks from './PatientChecks.vue';
import { clinicalGet, clinicalPost, convertBlobToBase64 } from '@/api/api';

vi.mock('vue-router', () => ({useRouter: () => ({push: vi.fn()})}));
vi.mock('@/api/api', () => ({clinicalGet: vi.fn(), clinicalPost: vi.fn(), convertBlobToBase64: vi.fn()}));

const stubs = {
  ElIcon: true,
  ElTag: true,
  ElButton: {
    props: ['nativeType', 'type', 'icon', 'loading', 'plain'],
    template: '<button :type="nativeType || \'button\'"><slot /></button>',
  },
};

async function selectFile(input, file) {
  Object.defineProperty(input.element, 'files', {configurable: true, value: file ? [file] : []});
  await input.trigger('change');
  await flushPromises();
}

describe('patient chest image attachment', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    clinicalGet.mockImplementation(path => Promise.resolve({data:{data:{
      doctors:[{user_id:'doctor-1', user_name:'演示医生'}], profile:{}, requests:[], 'patient-links':[],
    }[path]}}));
    clinicalPost.mockResolvedValue({data:{code:0}});
    convertBlobToBase64.mockResolvedValue('data:image/png;base64,ZGVtbw==');
  });

  it('opens the hidden picker, allows the same file again, and excludes a removed image from submission', async () => {
    const view = mount(PatientChecks, {global:{stubs}});
    await flushPromises();
    const input = view.get('input[type=file]');
    const image = new File(['demo'], 'demo-chest.png', {type:'image/png'});
    expect(input.element.hidden).toBe(true);
    expect(view.find('.selected-file').exists()).toBe(false);
    const openPicker = vi.spyOn(input.element, 'click').mockImplementation(() => {});
    await view.get('.file-picker').trigger('click');
    expect(openPicker).toHaveBeenCalledOnce();

    await view.get('#check-doctor').setValue('doctor-1');
    await view.get('input[type=checkbox]').setValue(true);
    for (let attempt = 0; attempt < 2; attempt += 1) {
      await selectFile(input, image);
      expect(view.get('.selected-file').text()).toContain(image.name);
      expect(view.get('button[type=submit]').element.disabled).toBe(false);
      await view.get('.file-remove').trigger('click');
      expect(view.find('.selected-file').exists()).toBe(false);
      expect(view.get('button[type=submit]').element.disabled).toBe(true);
    }
    expect(convertBlobToBase64).toHaveBeenCalledTimes(2);

    await view.get('#check-complaint').setValue('用于验证移除附件的合成主诉');
    await view.get('form').trigger('submit');
    await flushPromises();
    expect(clinicalPost).toHaveBeenCalledWith('requests', expect.objectContaining({
      doctor_id:'doctor-1', imageBase64:'', consentAccepted:true,
    }));
    view.unmount();
  });

  it('keeps the selected file when the picker is cancelled or a replacement cannot be used', async () => {
    const view = mount(PatientChecks, {global:{stubs}});
    await flushPromises();
    const input = view.get('input[type=file]');
    const original = new File(['demo'], 'original.png', {type:'image/png'});
    const replacement = new File(['large'], 'replacement.png', {type:'image/png'});
    Object.defineProperty(replacement, 'size', {value:12 * 1024 * 1024 + 1});
    await selectFile(input, original);
    await selectFile(input, null);
    await selectFile(input, replacement);
    expect(view.get('.file-error').text()).toContain('12 MiB');
    expect(view.get('.selected-file').text()).toContain(original.name);

    convertBlobToBase64.mockRejectedValueOnce(new Error('read failed'));
    await selectFile(input, new File(['demo'], 'unreadable.png'));
    expect(view.get('.file-error').text()).toContain('读取胸片失败');
    expect(view.get('.selected-file').text()).toContain(original.name);
    view.unmount();
  });
});
