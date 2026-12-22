import { flushPromises, shallowMount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import MultimodalDiagnosis from './MultimodalDiagnosis.vue';
import { clinicalGet, clinicalPost, getUserInfo, multimodalDiagnosisSubmitTask, searchKnownPatients } from '@/api/api';

vi.mock('@/api/api', () => ({
  getCookie: vi.fn(() => 'doctor-id'),
  getUserInfo: vi.fn(),
  multimodalDiagnosisSubmitTask: vi.fn(),
  exportReportPDF: vi.fn(),
  getDiagnosisReports: vi.fn(),
  getDiagnosisReportEvidence: vi.fn(),
  associateDiagnosisReport: vi.fn(),
  searchKnownPatients: vi.fn(),
  queueDiagnosisReview: vi.fn(),
  followDiagnosisReview: vi.fn(),
  clinicalGet: vi.fn(),
  clinicalPost: vi.fn(),
}));
vi.mock('@/utils/tools', () => ({ errHandle: vi.fn(), successHandle: vi.fn() }));

let view;
const stubs = Object.fromEntries([
  'ElContainer', 'ElHeader', 'ElMain', 'ElCard', 'ElIcon', 'ElScrollbar',
  'ElTable', 'ElInput', 'ElSelect', 'ElOption', 'ElRadioGroup', 'ElRadio',
  'ElImage', 'ElTag', 'ElPagination', 'ElCheckbox', 'ElAutocomplete',
].map(name => [name, true]));
stubs.ElButton = { template: '<button><slot /></button>' };
stubs.ElDialog = { template: '<div />' };
stubs.ElTableColumn = { template: '<div />' };
stubs.ElAutocomplete = { template: '<div />' };
stubs.RouterLink = true;

function render() {
  return shallowMount(MultimodalDiagnosis, {
    global: {
      renderStubDefaultSlot: true,
      stubs,
      directives: { loading() {} },
      mocks: { $message: { warning: vi.fn(), error: vi.fn(), success: vi.fn() } },
    },
  });
}

describe('diagnosis image intake', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    clinicalPost.mockResolvedValue({ data: { code: 0, data: { format: 'JPEG', width: 512, height: 512, quality: { warnings: [] }, preview: 'data:image/jpeg;base64,preview' } } });
    getUserInfo.mockResolvedValue({
      data: { code: 0, userInfo: { role: 'doctor', userType: 'doctor', userName: '演示医生' } },
    });
    multimodalDiagnosisSubmitTask.mockResolvedValue({
      data: { code: 0, data: { report_data: { report_id: 'test-report', advice_list: [] } } },
    });
  });

  afterEach(() => {
    view?.unmount();
    view = undefined;
  });

  it('uses the authenticated role for the usage instructions', async () => {
    view = render();
    await flushPromises();
    expect(view.get('.usage-role').text()).toContain('当前身份：医师');
    expect(view.get('.usage-role').text()).not.toContain('在专业医师的指导下');
    view.unmount();
    getUserInfo.mockResolvedValue({
      data: { code: 0, userInfo: { role: 'admin', userType: 'doctor' } },
    });
    view = render();
    await flushPromises();
    expect(view.get('.usage-role').text()).toContain('当前身份：管理员');
  });

  it('uses a camera photo in the same upload payload and includes a pending complaint', async () => {
    view = render();
    await view.findAll('button').find(button => button.text() === '摄像头拍摄').trigger('click');
    const camera = view.findComponent({ name: 'ChestImageCamera' });
    expect(camera.exists()).toBe(true);
    camera.vm.$emit('capture', new File(['test image'], '摄像头拍摄.jpg', { type: 'image/jpeg' }));
    await vi.waitFor(() => expect(view.vm.imageReading).toBe(false));
    expect(view.vm.md_img_base64String).toMatch(/^data:image\/jpeg;base64,/);
    expect(view.get('.image-source-meta').text()).toContain('摄像头拍摄.jpg');
    expect(view.findComponent({ name: 'ChestImageCamera' }).exists()).toBe(false);

    await view.setData({
      md_input: '合成主诉',
      md_patient_name: '演示患者',
      md_patient_sex: '女',
      md_patient_age: '46',
      chestConfirmed: true,
    });
    await view.findAll('button').find(button => button.text() === '一键分析').trigger('click');
    await flushPromises();
    expect(multimodalDiagnosisSubmitTask).toHaveBeenCalledWith(expect.objectContaining({
      texts: ['合成主诉'],
      imageBase64: expect.stringMatching(/^data:image\/jpeg;base64,/),
      patient_name: '演示患者',
      patient_sex: '女',
      patient_age: '46',
    }));
  });

  it('shows the patient role and does not submit screening from that account', async () => {
    getUserInfo.mockResolvedValue({
      data: { code: 0, userInfo: { role: 'patient', userType: 'patient' } },
    });
    view = render();
    await flushPromises();
    expect(view.get('.usage-role').text()).toContain('当前身份：患者');
    await view.setData({ md_input: '合成主诉' });
    view.vm.getResult();
    expect(multimodalDiagnosisSubmitTask).not.toHaveBeenCalled();
  });

  it('retains the selected image when camera capture is cancelled', async () => {
    view = render();
    view.vm.readSelectedImage(new File(['previous'], 'existing.png', { type: 'image/png' }));
    await vi.waitFor(() => expect(view.vm.imageReading).toBe(false));
    const previous = view.vm.md_img_base64String;
    await view.setData({ cameraVisible: true });
    view.findComponent({ name: 'ChestImageCamera' }).vm.$emit('close');
    await flushPromises();
    expect(view.vm.md_img_base64String).toBe(previous);
    expect(view.vm.imageName).toBe('existing.png');
  });

  it('lists accessible patients in the picker and fills the full clinical profile in one selection', async () => {
    const patient = {patient_id:'p-1', patient_name:'示例患者', full_name:'示例患者', sex:'女', age:'45 岁', history:'示例过敏史', username:'patient-login'};
    searchKnownPatients.mockResolvedValue({data:{data:[patient]}});
    view = render();
    await flushPromises();
    await view.vm.loadPickerPatients();
    expect(searchKnownPatients).toHaveBeenCalledWith('');
    expect(view.vm.pickerPatients).toEqual([patient]);
    view.vm.selectPatient(patient);
    expect(view.vm.md_patient_name).toBe('示例患者');
    expect(view.vm.md_patient_sex).toBe('女');
    expect(view.vm.md_patient_age).toBe('45 岁');
    expect(view.vm.patientHistory).toBe('示例过敏史');
    await view.setData({md_input:'合成主诉'});
    view.vm.getResult();
    await flushPromises();
    expect(multimodalDiagnosisSubmitTask).toHaveBeenCalledWith(expect.objectContaining({patientId:'p-1',patient_name:'示例患者',patient_history:'示例过敏史',texts:['合成主诉']}));
  });

  it('replaces the previous intake when loading a patient request', async () => {
    clinicalGet.mockResolvedValue({data:{data:{request_id:'request-2',patient:{patient_id:'p-2',full_name:'第二位患者',sex:'男',age:'40 岁',history:'既往史'},complaint:'新主诉',imageBase64:''}}});
    view = render();
    await flushPromises();
    await view.setData({md_input:'旧主诉',md_img_base64String:'old-image',imagePreview:'old-preview',chestConfirmed:true});
    await view.vm.loadClinicalRequest('request-2');
    expect(view.vm.md_input).toBe('');
    expect(view.vm.md_img_base64String).toBe('');
    expect(view.vm.imagePreview).toBe('');
    expect(view.vm.text_table).toEqual([{text:'新主诉'}]);
    expect(view.vm.patientHistory).toBe('既往史');
  });
});
