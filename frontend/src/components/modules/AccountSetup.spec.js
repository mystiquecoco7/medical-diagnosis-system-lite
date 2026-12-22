import { flushPromises, mount } from '@vue/test-utils';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import AccountSetup from './AccountSetup.vue';
import { clinicalGet, clinicalPost } from '@/api/api';

const push = vi.hoisted(() => vi.fn());
vi.mock('vue-router', () => ({useRouter: () => ({push}), useRoute: () => ({query:{}})}));
vi.mock('@/api/api', () => ({clinicalGet: vi.fn(), clinicalPost: vi.fn(), setCookie: vi.fn()}));

describe('role-specific onboarding', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    clinicalPost.mockResolvedValue({data:{code:0}});
  });

  it('saves patient details before entering the workspace', async () => {
    clinicalGet.mockResolvedValue({data:{role:'patient', complete:false, data:{full_name:'', sex:'', age:''}, account:{username:'patient-login',contact:'qa@example.test'}}});
    const view = mount(AccountSetup);
    await flushPromises();
    expect(view.get('.account-fields input').element.value).toBe('patient-login');
    expect(view.findAll('.account-fields input')[1].element.value).toBe('qa@example.test');
    const fields = view.findAll('fieldset')[1].findAll('input');
    await fields[0].setValue('演示患者');
    await view.get('select').setValue('女');
    await fields[1].setValue('45 岁');
    await view.get('form').trigger('submit');
    await flushPromises();
    expect(clinicalPost).toHaveBeenCalledWith('profile', expect.objectContaining({full_name:'演示患者', sex:'女', age:'45 岁', history:'', account:expect.objectContaining({contact:'qa@example.test'})}));
    expect(push).toHaveBeenCalledWith({name:'ClinicalWorkspace'});
  });

  it('submits credentials and stays in pending review', async () => {
    clinicalGet.mockResolvedValue({data:{role:'doctor_pending', complete:false, data:{}}});
    const view = mount(AccountSetup);
    await flushPromises();
    const values = ['示例医师', '演示医院', '呼吸内科', '主治医师', 'DEMO-ONLY'];
    for (const [index, field] of view.findAll('fieldset')[1].findAll('input').entries()) await field.setValue(values[index]);
    await view.get('form').trigger('submit');
    await flushPromises();
    expect(clinicalPost).toHaveBeenCalledWith('doctor-profile', expect.objectContaining({full_name:values[0], license_number:values[4]}));
    expect(view.get('[role="status"]').text()).toContain('等待管理员核验');
    expect(push).not.toHaveBeenCalled();
  });

  it('lets an approved doctor update ordinary information without resubmitting verified credentials', async () => {
    clinicalGet.mockResolvedValue({data:{role:'doctor', complete:true, data:{verified_at:1,full_name:'已审核医师'},account:{username:'doctor-login',contact:'old@example.test'}}});
    const view = mount(AccountSetup);
    await flushPromises();
    await view.findAll('.account-fields input')[1].setValue('new@example.test');
    expect(view.findAll('fieldset')[1].element.disabled).toBe(true);
    await view.get('form').trigger('submit');
    await flushPromises();
    expect(clinicalPost).toHaveBeenCalledWith('account-profile', expect.objectContaining({contact:'new@example.test'}));
    expect(push).toHaveBeenCalledWith({name:'ClinicalWorkspace'});
  });
});
