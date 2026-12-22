import { flushPromises, mount } from '@vue/test-utils';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import AccountSetup from './AccountSetup.vue';
import { clinicalGet, clinicalPost } from '@/api/api';

const push = vi.hoisted(() => vi.fn());
vi.mock('vue-router', () => ({useRouter: () => ({push})}));
vi.mock('@/api/api', () => ({clinicalGet: vi.fn(), clinicalPost: vi.fn(), setCookie: vi.fn()}));

describe('role-specific onboarding', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    clinicalPost.mockResolvedValue({data:{code:0}});
  });

  it('saves patient details before entering the workspace', async () => {
    clinicalGet.mockResolvedValue({data:{role:'patient', complete:false, data:{full_name:'', sex:'', age:''}}});
    const view = mount(AccountSetup);
    await flushPromises();
    const fields = view.findAll('input');
    await fields[0].setValue('演示患者');
    await view.get('select').setValue('女');
    await fields[1].setValue('45 岁');
    await view.get('form').trigger('submit');
    await flushPromises();
    expect(clinicalPost).toHaveBeenCalledWith('profile', {full_name:'演示患者', sex:'女', age:'45 岁', history:''});
    expect(push).toHaveBeenCalledWith({name:'ClinicalWorkspace'});
  });

  it('submits credentials and stays in pending review', async () => {
    clinicalGet.mockResolvedValue({data:{role:'doctor_pending', complete:false, data:{}}});
    const view = mount(AccountSetup);
    await flushPromises();
    const values = ['示例医师', '演示医院', '呼吸内科', '主治医师', 'DEMO-ONLY'];
    for (const [index, field] of view.findAll('input').entries()) await field.setValue(values[index]);
    await view.get('form').trigger('submit');
    await flushPromises();
    expect(clinicalPost).toHaveBeenCalledWith('doctor-profile', expect.objectContaining({full_name:values[0], license_number:values[4]}));
    expect(view.get('[role="status"]').text()).toContain('等待管理员核验');
    expect(push).not.toHaveBeenCalled();
  });
});
