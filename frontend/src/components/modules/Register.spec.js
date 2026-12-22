import { flushPromises, mount } from '@vue/test-utils';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import Register from './Register.vue';
import { register } from '@/api/api';

const push = vi.hoisted(() => vi.fn());
vi.mock('vue-router', () => ({ useRouter: () => ({push}) }));
vi.mock('@/api/api', () => ({ register: vi.fn() }));

function render() {
  return mount(Register, { global: { stubs: { ElDialog: true, ElButton: true, RouterLink: true } } });
}

async function fill(wrapper, username = '演示医生') {
  await wrapper.get('#register-username').setValue(username);
  await wrapper.get('#register-password').setValue('ExampleQA-4729');
  await wrapper.get('#register-confirmation').setValue('ExampleQA-4729');
}

describe('registration display flow', () => {
  beforeEach(() => vi.resetAllMocks());

  it('does not submit blank usernames or assumed consent', async () => {
    const view = render();
    await fill(view, '   ');
    await view.get('form').trigger('submit');
    expect(view.get('[role="alert"]').text()).toContain('用户名');
    await fill(view);
    await view.get('form').trigger('submit');
    expect(view.get('[role="alert"]').text()).toContain('须知');
    expect(register).not.toHaveBeenCalled();
  });

  it('submits once and sends the login name to the login page after success', async () => {
    let respond;
    register.mockImplementation(() => new Promise(resolve => { respond = resolve; }));
    const view = render();
    await fill(view);
    await view.get('#register-consent').setValue(true);
    await view.get('form').trigger('submit');
    await view.get('form').trigger('submit');
    expect(register).toHaveBeenCalledTimes(1);
    expect(register).toHaveBeenCalledWith(expect.objectContaining({role: 'patient'}));
    respond({ data: {code: 0, userId: 'internal-id', username: '演示医生', role: 'patient'} });
    await flushPromises();
    expect(view.get('[role="status"]').text()).toContain('演示医生');
    expect(view.get('[role="status"]').text()).toContain('账号身份：患者');
    expect(view.text()).not.toContain('internal-id');
    await view.get('button').trigger('click');
    expect(push).toHaveBeenCalledWith({name: 'Login', query: {username: '演示医生'}});
  });

  it('rejects a successful response with the wrong role', async () => {
    register.mockResolvedValue({data: {code: 0, username: '演示患者', role: 'doctor'}});
    const view = render();
    await fill(view, '演示患者');
    await view.get('#register-consent').setValue(true);
    await view.get('form').trigger('submit');
    await flushPromises();
    expect(view.get('[role="alert"]').text()).toContain('身份与所选身份不一致');
    expect(view.find('[role="status"]').exists()).toBe(false);
  });
});
