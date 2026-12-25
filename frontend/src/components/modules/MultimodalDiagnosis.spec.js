import { flushPromises, shallowMount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import MultimodalDiagnosis from './MultimodalDiagnosis.vue';
import { clinicalGet, clinicalPost, getUserInfo, multimodalDiagnosisSubmitTask, searchKnownPatients, getDiagnosisReports, getDiagnosisReportEvidence, confirmDiagnosisGuidance, associateDiagnosisReport } from '@/api/api';

vi.mock('@/api/api', () => ({
  getCookie: vi.fn(() => 'doctor-id'),
  getUserInfo: vi.fn(),
  multimodalDiagnosisSubmitTask: vi.fn(),
  exportReportPDF: vi.fn(),
  getDiagnosisReports: vi.fn(),
  getDiagnosisReportEvidence: vi.fn(),
  associateDiagnosisReport: vi.fn(),
  confirmDiagnosisGuidance: vi.fn(),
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
      mocks: { $message: { warning: vi.fn(), error: vi.fn(), success: vi.fn(), info: vi.fn() } },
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
    getDiagnosisReports.mockResolvedValue({data:{data:[],total:0}});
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
    await flushPromises();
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
    }), expect.any(Function), expect.any(AbortSignal));
  });

  it('shows progress below the intake until the report is available', async () => {
    let complete;
    multimodalDiagnosisSubmitTask.mockReturnValue(new Promise(resolve => { complete = resolve; }));
    view = render();
    await flushPromises();
    expect(view.find('.local-screening-progress').exists()).toBe(false);
    await view.setData({md_input: '合成主诉'});
    await view.get('.image-analyze-button').trigger('click');
    const progress = view.get('.local-screening-progress');
    expect(progress.element.previousElementSibling).toBe(view.get('.screening-intake').element);
    expect(view.vm.md_resultFormVisible).toBe(false);
    const [, onProgress] = multimodalDiagnosisSubmitTask.mock.calls[0];
    onProgress({stage: 'text', status: 'running'});
    expect(view.vm.screeningExecution.text).toBe('running');

    complete({data: {code: 0, data: {report_data: {report_id: 'test-report', advice_list: []}}}});
    await flushPromises();
    expect(view.find('.local-screening-progress').exists()).toBe(false);
    expect(view.vm.md_resultFormVisible).toBe(true);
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

  it('searches registered patient names before a full-profile selection', async () => {
    const patient = {patient_id:'p-1', patient_name:'示例患者', full_name:'示例患者', sex:'女', age:'45 岁', history:'示例过敏史', username:'patient-login'};
    const otherPatient = {...patient, patient_id:'p-2', age:'53 岁', username:'other-login'};
    searchKnownPatients.mockResolvedValue({data:{data:[otherPatient, patient]}});
    view = render();
    await flushPromises();
    await view.vm.openPatientPicker('intake');
    expect(view.vm.pickerPatients).toEqual([]);
    await view.setData({pickerQuery:'示例'});
    await view.vm.loadPickerPatients();
    expect(searchKnownPatients).toHaveBeenCalledWith('示例');
    expect(view.vm.pickerPatients).toEqual([otherPatient, patient]);
    await view.setData({pickerChoice:view.vm.pickerPatients[1]});
    expect(view.vm.selectedPatientId).toBe('');
    view.vm.choosePickerPatient(view.vm.pickerChoice);
    expect(view.vm.md_patient_name).toBe('示例患者');
    expect(view.vm.md_patient_sex).toBe('女');
    expect(view.vm.md_patient_age).toBe('45 岁');
    expect(view.vm.patientHistory).toBe('示例过敏史');
    await view.setData({md_input:'合成主诉'});
    view.vm.getResult();
    await flushPromises();
    expect(multimodalDiagnosisSubmitTask).toHaveBeenCalledWith(expect.objectContaining({patientId:'p-1',patient_name:'示例患者',patient_history:'示例过敏史',texts:['合成主诉']}), expect.any(Function), expect.any(AbortSignal));
  });

  it('searches the patient name and offers matching linked profiles and manual historical suggestions', async () => {
    const patient = {patient_id:'p-3', patient_name:'小测试', full_name:'小测试', username:'test-patient', sex:'女', age:'30 岁', history:'测试健康史'};
    const historical = {patient_name:'小历史',sex:'男',age:'42',report_id:'old-report',last_checked_at:1700000000};
    searchKnownPatients.mockResolvedValue({data:{data:[patient],historical:[historical]}});
    view = render();
    await flushPromises();
    const callback = vi.fn();
    await view.vm.suggestPatients('小', callback);
    expect(searchKnownPatients).toHaveBeenCalledWith('小');
    expect(callback).toHaveBeenCalledWith([
      expect.objectContaining({value:'小测试',patient_id:'p-3'}),
      expect.objectContaining({value:'小历史',historical:true})
    ]);
    view.vm.selectPatient(callback.mock.calls[0][0][1]);
    expect(view.vm.selectedPatientId).toBe('');
    expect(view.vm.md_patient_name).toBe('小历史');
    expect(view.vm.md_patient_sex).toBe('男');
    expect(view.vm.md_patient_age).toBe('42');
    await view.vm.selectNameSuggestion(callback.mock.calls[0][0][0]);
    expect(view.vm.patientPickerVisible).toBe(true);
    expect(view.vm.pickerQuery).toBe('小测试');
    expect(view.vm.selectedPatientId).toBe('');
    expect(view.vm.pickerChoice).toBeNull();
    view.vm.choosePickerPatient(view.vm.pickerPatients[0]);
    expect(view.vm.selectedPatientId).toBe('p-3');
    expect(view.vm.md_patient_name).toBe('小测试');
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

  it('reopens a completed screening without submitting another AI analysis', async () => {
    view = render();
    await flushPromises();
    await view.setData({md_input:'测试主诉'});
    view.vm.getResult();
    await flushPromises();
    await view.setData({md_resultFormVisible:false});
    view.vm.getResult();
    expect(view.vm.md_resultFormVisible).toBe(true);
    expect(multimodalDiagnosisSubmitTask).toHaveBeenCalledTimes(1);
  });

  it('offers the most recent persisted report after a page reload', async () => {
    getDiagnosisReports.mockResolvedValue({data:{data:[{report_id:'saved-report',patient_name:'已检查患者'}]}});
    getDiagnosisReportEvidence.mockResolvedValue({data:{data:{report_data:{report_id:'saved-report',patient_name:'已检查患者'},evidence:[],reviews:{},review_jobs:{}}}});
    view = render();
    await flushPromises();
    expect(view.vm.recentReport.report_id).toBe('saved-report');
    view.vm.openSavedReport('saved-report');
    await flushPromises();
    expect(view.vm.evidenceReport.report_id).toBe('saved-report');
    expect(multimodalDiagnosisSubmitTask).not.toHaveBeenCalled();
  });

  it('confirms the doctor diagnosis before publishing selected guideline references', async () => {
    const source = {id:'nice-cap', draft:'核对严重程度。', url:'https://www.nice.org.uk/guidance/ng250'};
    confirmDiagnosisGuidance.mockResolvedValue({data:{code:0,data:{conclusion:'社区获得性肺炎',sources:[source]}}});
    associateDiagnosisReport.mockResolvedValue({data:{code:0,version:1,medrecId:'mr-1',guideline_sources:[source]}});
    view = render();
    await flushPromises();
    await view.setData({md_reportData:{report_id:'report-1'}, linkPatientId:'p-1', doctorConclusion:'社区获得性肺炎'});
    await view.vm.saveCareDiagnosis();
    expect(confirmDiagnosisGuidance).toHaveBeenCalledWith('report-1', '社区获得性肺炎', 0);
    view.vm.addGuideline(source);
    view.vm.addGuideline(source);
    expect(view.vm.doctorAdvice).toBe(source.draft);
    expect(view.vm.guidelineSourceIds).toEqual(['nice-cap']);
    await view.vm.linkReport();
    expect(associateDiagnosisReport).not.toHaveBeenCalled();
    await view.setData({linkConfirmed:true});
    await view.vm.linkReport();
    expect(associateDiagnosisReport).toHaveBeenCalledWith('report-1', 'p-1', expect.objectContaining({
      conclusion:'社区获得性肺炎', advice:source.draft, guidelineSourceIds:['nice-cap'],
    }));
    expect(view.vm.publication.guideline_sources).toEqual([source]);
    expect(view.vm.linkedRecord.medrec_id).toBe('mr-1');
  });

  it('fills plain-language advice before diagnosis confirmation and preserves manual edits', async () => {
    view = render();
    await flushPromises();
    await view.setData({patientSummary:'医师已填写的说明', savedReviews:{deep:{results:[{
      role:'汇总角色', status:'completed', patient_summary:'AI 说明', patient_directions:'待核对影子的原因',
      patient_next_steps:'带上胸片与旧片，记录咳嗽持续时间。', paragraphs:[{title:'专科术语',text:'技术描述'}],
    }]}}});
    expect(view.vm.careDraft).toBeNull();
    view.vm.importReviewDraft();
    expect(view.vm.patientSummary).toBe('医师已填写的说明');
    expect(view.vm.diagnosticDirections).toBe('待核对影子的原因');
    expect(view.vm.doctorAdvice).toBe('带上胸片与旧片，记录咳嗽持续时间。');
    expect(view.vm.canImportPatientDraft).toBe(false);
  });

  it('previews updated advice with the current assessment and only applies the selected section', async () => {
    view = render();
    await flushPromises();
    clinicalPost.mockResolvedValue({data:{data:{patient_summary:'更新的检查说明', patient_next_steps:'更新后的就诊建议'}}});
    await view.setData({md_reportData:{report_id:'report-1'}, cloudAvailable:true, doctorConclusion:'病因待明确',
      careFollowup:'补充了旧片', doctorAdvice:'医师已写建议', patientSummary:'原检查说明', linkConfirmed:true});
    await view.vm.requestCareUpdate();
    expect(clinicalPost).toHaveBeenCalledWith('report-advice-update', expect.objectContaining({
      reportId:'report-1', conclusion:'病因待明确', followup:'补充了旧片', advice:'医师已写建议', consentAccepted:true,
    }));
    expect(view.vm.doctorAdvice).toBe('医师已写建议');
    view.vm.applyCareUpdate(view.vm.careUpdateChanges.find(change=>change.key === 'patient_next_steps'));
    expect(view.vm.doctorAdvice).toBe('更新后的就诊建议');
    expect(view.vm.patientSummary).toBe('原检查说明');
    expect(view.vm.linkConfirmed).toBe(false);
  });

  it('issues a standalone patient report without linking an account', async () => {
    associateDiagnosisReport.mockResolvedValue({data:{code:0,version:1,medrecId:null,guideline_sources:[]}});
    view = render();
    await flushPromises();
    await view.setData({md_reportData:{report_id:'temporary-1'}, careDraft:{conclusion:'已复核'},
      linkConfirmed:true, doctorConclusion:'已复核', patientSummary:'检查说明', diagnosticDirections:'待确认方向'});
    await view.vm.linkReport();
    expect(associateDiagnosisReport).toHaveBeenCalledWith('temporary-1', '', expect.objectContaining({
      temporary:true, patientSummary:'检查说明', diagnosticDirections:'待确认方向',
    }));
    expect(view.vm.linkedRecord).toBeNull();
    expect(view.vm.publication.version).toBe(1);
  });
});
