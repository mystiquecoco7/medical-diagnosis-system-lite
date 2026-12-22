<script>
import { Star, Opportunity, Promotion, Document, Setting, Upload, Camera } from "@element-plus/icons-vue";
import 'element-plus/dist/index.css';
import { getUserInfo, getCookie, multimodalDiagnosisSubmitTask, exportReportPDF, getDiagnosisReports, getDiagnosisReportEvidence, associateDiagnosisReport, searchKnownPatients, queueDiagnosisReview, followDiagnosisReview, clinicalGet, clinicalPost } from '@/api/api';
import { errHandle, successHandle } from  "@/utils/tools";
import EvidenceWorkbench from './EvidenceWorkbench.vue';
import ChestImageCamera from './ChestImageCamera.vue';

export default
{
    name:'MultimodalDiagnosis',
    components:
    {
      EvidenceWorkbench,
      ChestImageCamera,
      "Star":Star,
      "Opportunity":Opportunity,
      "Promotion":Promotion,
      "Document":Document,
      "Setting":Setting,
      Upload,
      Camera
    },
    data()
    {
      return{
        md_userId:'',
        md_userRole: '',
        md_input:'',
        md_resultFormVisible:false,
        md_img_base64String:'',
        imageName: '',
        imageReadId: 0,
        cameraVisible: false,
        imageQuality: null,
        imageQualityError: '',
        imagePreview: '',
        chestConfirmed: false,
        requestId: '',
        requestProcessed: false,
        intakeReportId: '',
        recentReport: null,
        selectedPatientId: '',
        patientLookup: '',
        patientHistory: '',
        patientPickerVisible: false,
        pickerPurpose: 'intake',
        pickerQuery: '',
        pickerPatients: [],
        pickerLoading: false,
        pickerError: '',
        inviteAccount: '',
        inviteMessage: '',
        inviteSending: false,
        md_text_language:'zh',
        text_table: [],  
        md_analyzing: false,
        md_fullReportVisible: false,

        md_patient_name: '',
        md_patient_sex: '',
        md_patient_age: '',
        imageReading: false,
        submittedImage: '',
        evidence: [],
        evidenceWarning: '',
        localElapsed: 0,
        cloudAvailable: false,
        cloudConfigured: null,
        cloudAuthorized: null,
        reviewResult: null,
        reviewMode: '',
        savedReviews: {},
        pendingMode: '',
        reviewStage: '',
        reviewReconnectMode: '',
        reviewController: null,
        evidenceReport: null,
        reportHistoryVisible: false,
        reportHistory: [],
        reportHistoryLoading: false,
        reportHistoryQuery: '',
        reportHistoryState: 'all',
        reportHistoryPage: 1,
        reportHistoryTotal: 0,
        openingReportId: '',
        linkPatientId: '',
        linkPatientName: '',
        linkConfirmed: false,
        linkSaving: false,
        doctorConclusion: '',
        doctorAdvice: '',
        publication: null,
        linkedRecord: null,
        canAssociate: false,
        
        // 医生信息（从登录用户获取）
        md_doctor_name: '',
        md_doctor_hospital: '',
        md_doctor_department: '',
        md_doctor_phone: '',
        
        // 热力图
        // 完整报告弹窗
        md_reportData: {
            report_id: '',
            patient_name: '',
            patient_sex: '',
            patient_age: '',
            doctor_name: '',
            doctor_hospital: '',
            doctor_department: '',
            doctor_phone: '',
            created_at: '',
            image_type: '',
            resnet_score: '',
            lesion_location: '',
            image_findings: '',
            symptoms_text: '',
            extracted_symptoms: '',
            initial_diagnosis: '',
            final_diagnosis: '',
            severity: '',
            severity_display: '',
            reasoning: '',
            advice_list: [],
            heatmap_image: ''
        }
        
      }
    },
    methods: {
    md_pageLoad() {
        this.md_userId = getCookie('userId');
        
        getUserInfo(this.md_userId).then((res) => {
            const info = res.data?.userInfo;
            if (!info || res.data.code !== 0) return;
            // role is the server's permission field; userType is the editable profile type.
            this.md_userRole = info.role || '';
            this.md_doctor_name = info.displayName || info.userName || '';
            this.md_doctor_hospital = info.clinicalProfile?.hospital || info.userFrom || '';
            this.md_doctor_phone = info.userContact || '';
            this.md_doctor_department = info.department || '';
            if (this.md_userRole === 'doctor') this.loadRecentReport();
        }).catch(() => {
            this.md_userRole = '';
        });
    },
    
    deleteRow(index) {
        this.text_table.splice(index, 1);
    },
    
    addRow() {
        const text = this.md_input.trim();
        if (!text) return;
        this.text_table.push({text});
        this.md_input = '';
    },
    
    openFilePicker() {
        this.$refs.md_imgShow?.click();
    },

    handleFileChange() {
        const picker = this.$refs.md_imgShow;
        const file = picker.files?.[0];
        picker.value = '';
        if (file) this.readSelectedImage(file);
    },

    useCameraImage(file) {
        this.cameraVisible = false;
        this.readSelectedImage(file);
    },

    readSelectedImage(file) {
        if (file.size > 12 * 1024 * 1024) {
            this.$message.warning('图片不能超过 12 MiB');
            return;
        }
        const readId = ++this.imageReadId;
        const reader = new FileReader();
        this.imageReading = true;
        reader.onload = async () => {
            if (readId !== this.imageReadId) return;
            this.md_img_base64String = reader.result;
            this.imageName = file.name;
            this.chestConfirmed = false;
            await this.checkSelectedImage(readId);
        };
        reader.onerror = () => {
            if (readId !== this.imageReadId) return;
            this.imageReading = false;
            this.$message.error('图片读取失败，请重新选择');
        };
        reader.readAsDataURL(file);
    },

    clearSelectedImage() {
        ++this.imageReadId;
        this.imageReading = false;
        this.imageName = '';
        this.md_img_base64String = '';
        this.imageQuality = null;
        this.imagePreview = '';
        this.imageQualityError = '';
        this.chestConfirmed = false;
    },

    async checkSelectedImage(readId) {
        this.imageReading = true;
        this.imageQuality = null;
        this.imageQualityError = '';
        this.imagePreview = '';
        try {
            const {data} = await clinicalPost('check-image', {imageBase64: this.md_img_base64String});
            if (readId !== this.imageReadId) return;
            this.imageQuality = data.data;
            this.imagePreview = data.data.preview || '';
        } catch (error) {
            if (readId !== this.imageReadId) return;
            this.imageQualityError = error.response?.data?.detail || '无法完成影像质量检查，请重试';
        } finally {
            if (readId === this.imageReadId) this.imageReading = false;
        }
    },

    async loadRecentReport() {
        try {
            const {data} = await getDiagnosisReports({page:1,limit:1,query:'',state:'all'});
            if (!this.intakeReportId) this.recentReport = data.data?.[0] || null;
        } catch { /* Historical results remain accessible through report history. */ }
    },

    openSavedReport(reportId) {
        if (!reportId) return;
        if (this.evidenceReport?.report_id === reportId) {
            this.md_fullReportVisible = false;
            this.md_resultFormVisible = true;
        } else this.openHistoricalEvidence(reportId);
    },

    async openPatientPicker(purpose = 'intake') {
        this.pickerPurpose = purpose;
        this.pickerQuery = '';
        this.pickerError = '';
        this.inviteMessage = '';
        this.inviteAccount = '';
        this.patientPickerVisible = true;
        await this.loadPickerPatients();
    },

    async loadPickerPatients() {
        this.pickerLoading = true;
        this.pickerError = '';
        try {
            const {data} = await searchKnownPatients(this.pickerQuery.trim());
            this.pickerPatients = data.data || [];
        } catch (err) { this.pickerPatients=[]; this.pickerError=err.response?.data?.detail || '无法加载患者列表'; }
        finally { this.pickerLoading=false; }
    },

    choosePickerPatient(patient) {
        if (this.pickerPurpose === 'publish') {
            this.linkPatientId = patient.patient_id;
            this.linkPatientName = patient.full_name || patient.patient_name;
            this.linkConfirmed = false;
        } else this.selectPatient(patient);
        this.patientPickerVisible = false;
    },

    async sendPatientInvite() {
        if (!this.inviteAccount.trim() || this.inviteSending) return;
        this.inviteSending = true;
        this.pickerError = '';
        try {
            const {data} = await clinicalPost('patient-links',{account:this.inviteAccount.trim()});
            this.inviteMessage = data.state === 'approved' ? '该患者已关联，请刷新列表选择。' : '申请已发送。请患者登录「我的检查」，点击同意关联，然后刷新列表。';
            await this.loadPickerPatients();
        } catch (err) { this.pickerError = err.response?.data?.detail || '发送关联申请失败'; }
        finally { this.inviteSending = false; }
    },

    selectPatient(patient) {
        this.selectedPatientId = patient.patient_id;
        this.patientLookup = patient.patient_name || patient.full_name;
        this.md_patient_name = patient.full_name || patient.patient_name;
        this.md_patient_sex = patient.sex || '';
        this.md_patient_age = patient.age || '';
        this.patientHistory = patient.history || '';
        this.chestConfirmed = false;
    },

    resetIntake() {
        this.requestId = '';
        this.requestProcessed = false;
        this.intakeReportId = '';
        this.selectedPatientId = '';
        this.md_patient_name = '';
        this.md_patient_sex = '';
        this.md_patient_age = '';
        this.patientHistory = '';
        this.patientLookup = '';
        this.md_input = '';
        this.text_table = [];
        this.clearSelectedImage();
    },

    async loadClinicalRequest(id) {
        try {
            const {data} = await clinicalGet('requests/' + encodeURIComponent(id));
            const entry = data.data;
            this.resetIntake();
            this.requestId = entry.request_id;
            this.requestProcessed = false;
            this.selectPatient(entry.patient);
            this.text_table = entry.complaint ? [{text: entry.complaint}] : [];
            this.md_img_base64String = entry.imageBase64 || '';
            this.chestConfirmed = false;
            if (this.md_img_base64String) {
                this.imageName = '患者提交的影像';
                await this.checkSelectedImage(++this.imageReadId);
            }
        } catch (error) {
            this.$message.error(error.response?.data?.detail || '无法加载检查请求');
        }
    },
    
    getResult() {
        if (this.intakeReportId) { this.openSavedReport(this.intakeReportId); return; }
        if (this.md_analyzing || this.imageReading || this.pendingMode || this.requestProcessed) return;
        if (this.md_userRole !== 'doctor') {
            this.$message.warning('胸片筛查由已审核医师完成');
            return;
        }
        this.addRow();
        if (this.text_table.length === 0 && !this.md_img_base64String) {
            this.$message.warning('请填写主诉或上传胸片');
            return;
        }
        if (this.md_img_base64String && (!this.chestConfirmed || !this.imageQuality || this.imageQualityError)) {
            this.$message.warning('请先完成影像检查并确认当前胸片');
            return;
        }
        
        this.md_analyzing = true;
        var text_arr = this.text_table.map(item => item.text);
        
        const requestData = {
            language: this.md_text_language,
            texts: text_arr,
            imageBase64: this.md_img_base64String,
            patient_name: this.md_patient_name || '待填写',
            patient_sex: this.md_patient_sex || '待填写',
            patient_age: this.md_patient_age || '待填写',
            patient_history: this.patientHistory,
            patientId: this.selectedPatientId,
            requestId: this.requestId,
            confirmedChestXray: this.chestConfirmed,
        };
        
        multimodalDiagnosisSubmitTask(requestData).then((res) => {
            if (res.data.code != 0) {
                errHandle("诊断失败：" + res.data.msg);
                this.md_analyzing = false;
                return;
            }
            
            const data = res.data.data;
            
            this.submittedImage = data.report_data?.image_preview || requestData.imageBase64;
            this.evidence = data.evidence || [];
            this.evidenceWarning = data.evidence_warning || '';
            this.localElapsed = data.elapsed_ms || 0;
            this.cloudAvailable = data.cloud_available === true;
            this.cloudConfigured = data.cloud_configured ?? null;
            this.cloudAuthorized = data.cloud_authorized ?? null;
            this.stopReviewStream();
            this.reviewResult = null;
            this.reviewMode = '';
            this.savedReviews = {};
            
            // 保存完整报告数据
            if (data.report_data) {
                this.md_reportData = data.report_data;
                this.evidenceReport = data.report_data;
                this.linkPatientId = data.assigned_patient_id || '';
                this.linkPatientName = data.assigned_patient_id ? data.report_data.patient_name : '';
                this.linkConfirmed = false;
                this.doctorConclusion = '';
                this.doctorAdvice = '';
                this.publication = null;
                this.linkedRecord = null;
                this.canAssociate = true;
                this.requestProcessed = true;
                this.intakeReportId = data.report_data.report_id;
                this.recentReport = {report_id: data.report_data.report_id, patient_name:data.report_data.patient_name, created_at:data.report_data.created_at};
            }
            
            // 显示弹窗
            this.md_resultFormVisible = true;
            this.md_analyzing = false;
            
        }).catch((err) => {
            this.md_analyzing = false;
            errHandle("请求失败：" + err.message);
        });
    },  

    viewFullReport() {
        this.md_resultFormVisible = false;
        this.md_fullReportVisible = true;
    },
    
    async exportPDF(reportId = this.md_reportData.report_id) {
        if (!reportId) {
            this.$message.warning('没有可导出的报告');
            return;
        }
        
        try {
            await exportReportPDF(reportId);
            this.$message.success('PDF导出成功');
        } catch (error) {
            this.$message.error('PDF导出失败');
        }
    },
    async requestEvidenceReview(mode) {
        if (this.pendingMode || this.reviewReconnectMode || !this.cloudAvailable || !this.evidenceReport?.report_id) return;
        if (this.savedReviews[mode]) { this.viewSavedReview(mode); return; }
        const reportId = this.evidenceReport.report_id;
        this.pendingMode = mode;
        this.reviewMode = mode;
        this.reviewResult = null;
        this.reviewStage = '';
        this.reviewReconnectMode = '';
        try {
            const {data} = await queueDiagnosisReview(reportId, mode);
            if (this.evidenceReport.report_id !== reportId) return;
            this.applyReviewState(mode, data.data);
            if (data.data.status === 'running') this.watchReview(reportId, mode);
        } catch (err) {
            if (this.evidenceReport?.report_id !== reportId) return;
            this.pendingMode = '';
            this.reviewResult = {status: 'unavailable', results: []};
            this.$message.error(err.response?.data?.detail || '云端暂不可用，已保留本地证据');
        }
    },
    applyReviewState(mode, state) {
        const running = state.status === 'running';
        this.pendingMode = running ? mode : '';
        this.reviewStage = state.stage || '';
        this.reviewMode = mode;
        if (!running) {
            this.reviewReconnectMode = '';
            this.reviewResult = state.result || {status: state.status, results: []};
            if (state.status === 'completed') this.savedReviews[mode] = this.reviewResult;
        }
    },
    async watchReview(reportId, mode) {
        this.reviewController?.abort();
        const controller = new AbortController();
        this.reviewController = controller;
        this.pendingMode = mode;
        this.reviewReconnectMode = '';
        try {
            await followDiagnosisReview(reportId, mode, controller.signal, state => {
                if (!controller.signal.aborted && this.reviewController === controller && this.evidenceReport?.report_id === reportId) this.applyReviewState(mode, state);
            });
            if (!controller.signal.aborted && this.reviewController === controller && this.pendingMode === mode) {
                this.pendingMode = '';
                this.reviewReconnectMode = mode;
            }
        } catch {
            if (!controller.signal.aborted) {
                this.pendingMode = '';
                this.reviewReconnectMode = mode;
            }
        } finally {
            if (this.reviewController === controller) this.reviewController = null;
        }
    },
    stopReviewStream() {
        this.reviewController?.abort();
        this.reviewController = null;
        this.pendingMode = '';
        this.reviewStage = '';
        this.reviewReconnectMode = '';
    },
    async openReportHistory() {
        this.reportHistoryVisible = true;
        await this.loadReportHistory(this.reportHistoryPage);
    },
    async loadReportHistory(page = 1) {
        if (this.reportHistoryLoading) return;
        this.reportHistoryLoading = true;
        try {
            const {data} = await getDiagnosisReports({
                page, limit: 10, query: this.reportHistoryQuery.trim(), state: this.reportHistoryState,
            });
            this.reportHistory = data.data || [];
            this.reportHistoryTotal = data.total || 0;
            this.reportHistoryPage = page;
        } catch {
            this.reportHistory = [];
            this.reportHistoryTotal = 0;
            this.$message.error('无法加载报告历史');
        } finally {
            this.reportHistoryLoading = false;
        }
    },
    async openHistoricalEvidence(reportId) {
        if (this.openingReportId || this.linkSaving) return;
        this.openingReportId = reportId;
        try {
            const {data} = await getDiagnosisReportEvidence(reportId);
            const snapshot = data.data;
            this.stopReviewStream();
            this.evidenceReport = snapshot.report_data;
            this.md_reportData = snapshot.report_data;
            this.publication = snapshot.publication || null;
            this.linkPatientId = snapshot.publication?.patient_id || snapshot.assigned_patient_id || '';
            this.linkPatientName = this.linkPatientId ? snapshot.report_data.patient_name : '';
            this.linkConfirmed = false;
            this.doctorConclusion = snapshot.publication?.conclusion || '';
            this.doctorAdvice = snapshot.publication?.advice || '';
            this.linkedRecord = snapshot.linked_record;
            this.canAssociate = snapshot.can_associate;
            this.submittedImage = snapshot.report_data.image_preview || '';
            this.evidence = snapshot.evidence;
            this.evidenceWarning = snapshot.evidence_warning;
            this.localElapsed = snapshot.elapsed_ms;
            this.cloudAvailable = snapshot.cloud_available;
            this.cloudConfigured = snapshot.cloud_configured ?? null;
            this.cloudAuthorized = snapshot.cloud_authorized ?? null;
            this.reviewResult = snapshot.review;
            this.savedReviews = snapshot.reviews;
            this.reviewMode = snapshot.reviews.deep ? 'deep' : snapshot.reviews.quick ? 'quick' : '';
            this.reportHistoryVisible = false;
            this.md_resultFormVisible = true;
            const jobs = Object.entries(snapshot.review_jobs || {});
            const active = jobs.find(([, job]) => job.status === 'running');
            if (active) {
                const [mode, state] = active;
                this.applyReviewState(mode, state);
                this.watchReview(reportId, mode);
            } else if (!this.reviewResult && jobs.length) {
                this.applyReviewState(...jobs[0]);
            }
        } catch (err) {
            this.$message.warning(err.response?.data?.detail || '无法打开历史报告');
        } finally {
            this.openingReportId = '';
        }
    },
    viewSavedReview(mode) {
        if (this.pendingMode || !this.savedReviews[mode]) return;
        this.reviewMode = mode;
        this.reviewResult = this.savedReviews[mode];
    },
    async linkReport() {
        if (!this.linkPatientId.trim() || !this.linkConfirmed || !this.doctorConclusion.trim() || this.linkSaving) return;
        this.linkSaving = true;
        try {
            const {data} = await associateDiagnosisReport(this.md_reportData.report_id, this.linkPatientId.trim(), {
                confirmed: true, conclusion: this.doctorConclusion.trim(), advice: this.doctorAdvice.trim(),
                expectedVersion: this.publication?.version || 0,
            });
            if (data.code !== 0) throw new Error(data.msg);
            this.linkedRecord = {medrec_id: data.medrecId};
            this.publication = {version: data.version, patient_id: this.linkPatientId,
                conclusion: this.doctorConclusion.trim(), advice: this.doctorAdvice.trim()};
            this.linkConfirmed = false;
            this.$message.success(data.msg);
        } catch (err) {
            this.$message.error(err.response?.data?.detail || err.message || '关联失败');
        } finally {
            this.linkSaving = false;
        }
    }
},  
mounted() {
    this.md_pageLoad();
    if (this.$route?.query?.request) this.loadClinicalRequest(this.$route.query.request);
    if (this.$route?.query?.report) this.openHistoricalEvidence(this.$route.query.report);
},
beforeUnmount() {
    ++this.imageReadId;
    this.stopReviewStream();
}
    

};

</script>
<template>
  <div class="common-layout" id="MultimodalDiagnosis-common-layout">
    <el-container style="height: 100%;">
      <el-container style="height: 100%;">
        <el-header id="MultimodalDiagnosis-elHeader">
          <div id="MultimodalDiagnosis-elHeader-title01">
            <div id="MultimodalDiagnosis-elHeader-title03">
              <span class="header-nowrap">智能多模态辅助诊疗系统</span>
            </div>
            <div id="MultimodalDiagnosis-elHeader-title02">
              <span class="header-nowrap">基于双向视觉文本对齐的辅助诊疗工作流</span><br>
              <span id="MultimodalDiagnosis-elHeader-title04">
                <span class="header-nowrap">Multimodal Intelligent Auxiliary Diagnosis Based on Deep Learning</span>
              </span>
            </div>
          </div>
        </el-header>
        <el-main>
          <div style="display: flex; flex-direction: column; height: 100%;">
            <div style="font-family: HPHS;">
              <el-card shadow="always" style="width: 100%; box-shadow: 0 0.35rem 0.35rem 0 rgba(0,0,0,0.5);"> 
                <div id="MultimodalDiagnosis-Label01">
                  <div style="padding-bottom: 0.2rem;">
                    <el-icon><Star /></el-icon>
                    上传胸部 X 光片（JPG、PNG、WebP、BMP 或受支持的 DICOM），也可拍摄已有胸片并填写主诉。
                  </div>
                  <div style="padding-bottom: 0.3rem;">
                    <el-icon><Star /></el-icon>
                    中文主诉可提取症状匹配词，影像模型分数和定位结果均为筛查线索。
                  </div>
                  <div class="usage-role">
                    <el-icon><Star /></el-icon>
                    <span v-if="md_userRole === 'doctor'">当前身份：<b>医师</b>。请结合临床信息核对筛查结果，辅助分析仅供专业复核。</span>
                    <span v-else-if="md_userRole === 'admin'">当前身份：<b>管理员</b>。医疗筛查由医师负责，请通过管理面板管理系统。</span>
                    <span v-else-if="md_userRole === 'patient'">当前身份：<b>患者</b>。胸片筛查由医师完成，您可在病历模块查看已关联的结果。</span>
                    <span v-else>当前账号尚未具备医师权限，请完成资质审核后使用。</span>
                  </div>
                </div>
              </el-card>
              <br />
            </div>
            <div style="flex: 1; display: flex;" v-loading="md_analyzing" element-loading-text="正在分析，请稍候" element-loading-background="rgba(0, 0, 0, 0.75)">
              <div style="width: 100%; height: 100%;">
                <el-card style="max-height: 100%; height: 100%;">
                  <div style="color: darkblue; font-weight: bold; display: flex; align-items: center;">
                    <el-icon><Document /></el-icon><span>待分析的诊断内容表</span>
                  </div>
                  <el-scrollbar height="calc(99vh - 21rem)">
                    <el-table :data="text_table">
                      <el-table-column type="index" label="序号" width="60%" />
                      <el-table-column prop="text" label="待分析的诊断内容" />
                      <el-table-column prop="operation" label="操作" width="75%">
                        <template #default="scope">
                          <el-button link type="primary" size="small" @click.prevent="deleteRow(scope.$index)">
                            删除
                          </el-button>
                        </template>
                      </el-table-column>
                    </el-table>
                  </el-scrollbar>
                </el-card>
              </div>



              <div style="width: 100%; background-color: rgb(200,200,200); padding: 1rem; margin-left: 1rem; border-radius: 10px;">
                


                <div class="patient-info" aria-label="患者基本信息">
                  <div class="patient-lookup">
                    <label>选择患者 · 一键填入档案</label>
                    <el-button type="primary" plain :disabled="!!selectedPatientId || !!requestId || md_analyzing || md_userRole !== 'doctor'" @click="openPatientPicker('intake')">{{ selectedPatientId ? `已选择：${patientLookup}` : '选择患者 / 发起关联' }}</el-button>
                    <small v-if="!selectedPatientId && !requestId">可从已关联患者中选择，或输入患者账号发起关联申请。</small>
                    <small v-if="requestId">已载入患者提交的检查请求</small>
                    <small v-else-if="selectedPatientId">已自动填写患者姓名、性别、年龄和健康史。</small>
                    <el-button v-if="selectedPatientId && !requestId" link type="primary" :disabled="md_analyzing || imageReading" @click="resetIntake">更换患者（清空本次填写）</el-button>
                    <el-button v-if="requestProcessed" link type="primary" @click="resetIntake">开始新检查</el-button>
                  </div>
                  <div class="patient-field patient-field-name">
                    <label for="screening-patient-name">患者姓名</label>
                    <el-input id="screening-patient-name" v-model="md_patient_name"
                      class="patient-field-control" placeholder="请输入患者姓名" size="large" :disabled="!!selectedPatientId" />
                  </div>
                  <div class="patient-field">
                    <label for="screening-patient-sex">性别</label>
                    <el-select id="screening-patient-sex" v-model="md_patient_sex"
                      class="patient-field-control" placeholder="请选择" size="large" aria-label="性别" :disabled="!!selectedPatientId">
                      <el-option label="男" value="男" />
                      <el-option label="女" value="女" />
                    </el-select>
                  </div>
                  <div class="patient-field">
                    <label for="screening-patient-age">年龄</label>
                    <el-input id="screening-patient-age" v-model="md_patient_age"
                      class="patient-field-control" placeholder="请输入年龄" size="large" :disabled="!!selectedPatientId" />
                  </div>
                  <div class="patient-lookup">
                    <label for="screening-patient-history">既往病史 / 过敏史</label>
                    <el-input id="screening-patient-history" v-model="patientHistory" type="textarea" :rows="2" maxlength="2000"
                      :readonly="!!selectedPatientId" placeholder="选择患者后自动带入，或由医师填写临时档案" />
                  </div>
                </div>

                <div style="color: darkblue; font-weight: bold; display: flex; align-items: center;">  
                  <el-icon><Setting /></el-icon><span>待分析诊断内容设置</span>
                </div>
                <div style="margin-left: 1rem;">
                  <div style="font-family: HPHS; margin: 0.5rem;">
                    添加待分析的诊断内容
                  </div>
                  <div style="width: 100%;">
                    <el-input v-model="md_input" placeholder="请输入主诉" style="width: 60%;" @keyup.enter="addRow()" />&nbsp;
                    <el-button type="primary" @click="addRow()">添加</el-button>
                  </div>
                </div>
                <div style="margin-left: 1rem;">
                  <div style="font-family: HPHS; margin: 0.5rem;">
                    语言类型：
                    <el-radio-group v-model="md_text_language">
                      <el-radio value="zh">中文</el-radio>
                      <el-radio value="en">英文</el-radio>
                    </el-radio-group>
                  </div>
                </div>
                <div class="image-source-section">
                  <div class="image-source-controls">
                    <div class="image-source-heading">胸片来源</div>
                    <input type="file" id="imgSelect" ref="md_imgShow" hidden
                      accept=".jpg,.jpeg,.png,.webp,.bmp,.dcm,.dicom" aria-label="上传胸片" @change="handleFileChange" />
                    <div class="image-source-actions">
                      <el-button type="primary" plain :disabled="md_analyzing || md_userRole === 'patient'" @click="openFilePicker">
                        <el-icon><Upload /></el-icon>选择文件
                      </el-button>
                      <el-button plain :disabled="md_analyzing || imageReading || md_userRole === 'patient'" @click="cameraVisible = true">
                        <el-icon><Camera /></el-icon>摄像头拍摄
                      </el-button>
                    </div>
                    <div class="image-source-meta" aria-live="polite">
                      <span v-if="imageReading">正在读取图片…</span>
                      <template v-else-if="imageName">
                        <span :title="imageName">{{ imageName }}</span>
                        <el-button link type="primary" :disabled="md_analyzing" @click="clearSelectedImage">移除</el-button>
                      </template>
                      <span v-else>普通图片或未压缩 CR/DX DICOM，最大 12 MiB</span>
                    </div>
                    <div v-if="imageQualityError" class="image-quality error" role="alert">{{ imageQualityError }}</div>
                    <div v-if="imageQuality" class="image-quality">
                      <strong>{{ imageQuality.format }} · {{ imageQuality.width }}×{{ imageQuality.height }}</strong>
                      <p v-if="imageQuality.quality.warnings.length">技术质量提示：{{ imageQuality.quality.warnings.join('；') }}</p>
                      <p v-else>技术指标未发现明显异常，仍需人工核对。</p>
                      <el-checkbox v-model="chestConfirmed">已核对胸片类型、清晰度和患者归属</el-checkbox>
                    </div>
                    <el-button class="image-analyze-button" type="primary" size="large" :loading="md_analyzing"
                      :disabled="!intakeReportId && (imageReading || !!pendingMode || md_userRole !== 'doctor' || (!!md_img_base64String && (!imageQuality || !chestConfirmed)))" @click="getResult">
                      <el-icon><Promotion /></el-icon>{{ intakeReportId ? '查看本次分析结果' : '一键分析' }}
                    </el-button>
                  </div>
                  <div class="image-source-preview" :class="{ 'has-image': md_img_base64String }">
                    <el-image v-if="imagePreview" :src="imagePreview" fit="contain" alt="所选胸片预览"
                      :preview-src-list="[imagePreview]" />
                    <span v-else>胸片预览</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </el-main>
      </el-container>
    </el-container>

    <ChestImageCamera v-if="cameraVisible" @close="cameraVisible = false" @capture="useCameraImage" />
    <div class="screening-history"><el-button v-if="recentReport" type="primary" plain @click="openSavedReport(recentReport.report_id)">最近分析结果</el-button><el-button plain @click="openReportHistory">历史报告</el-button></div>
    <el-dialog v-model="patientPickerVisible" title="选择与关联患者" width="min(680px,95vw)" append-to-body>
      <div class="picker-search">
        <el-input v-model="pickerQuery" placeholder="搜索姓名、账号名或患者编号" clearable @keyup.enter="loadPickerPatients" @clear="loadPickerPatients" />
        <el-button type="primary" :loading="pickerLoading" @click="loadPickerPatients">搜索 / 刷新</el-button>
      </div>
      <p v-if="pickerError" role="alert" class="picker-error">{{ pickerError }}</p>
      <p v-if="!pickerLoading && !pickerPatients.length">未找到已关联患者。可在下方发送关联申请，或让患者从「我的检查」提交检查资料。</p>
      <div class="picker-list" v-loading="pickerLoading">
        <button v-for="patient in pickerPatients" :key="patient.patient_id" type="button" @click="choosePickerPatient(patient)">
          <strong>{{ patient.patient_name }}</strong><span>{{ patient.username || patient.patient_id }} · {{ patient.sex || '待填写' }} · {{ patient.age || '待填写' }}</span><b>一键填入</b>
        </button>
      </div>
      <section class="picker-invite">
        <h4>关联新患者</h4><p>输入患者登录账号或 患者编号，由患者本人同意后即可读取健康档案并发布报告。</p>
        <div class="picker-search"><el-input v-model="inviteAccount" placeholder="患者登录账号或编号" maxlength="128" @keyup.enter="sendPatientInvite" /><el-button :loading="inviteSending" :disabled="!inviteAccount.trim()" @click="sendPatientInvite">发送关联申请</el-button></div>
        <p v-if="inviteMessage" role="status">{{ inviteMessage }}</p>
      </section>
    </el-dialog>
    <el-dialog v-model="reportHistoryVisible" title="历史报告" width="min(920px, 96vw)">
      <form class="history-filters" @submit.prevent="loadReportHistory()">
        <el-input v-model="reportHistoryQuery" clearable maxlength="100" aria-label="搜索报告" placeholder="患者姓名或报告编号" :disabled="reportHistoryLoading" @clear="loadReportHistory()" />
        <el-select v-model="reportHistoryState" aria-label="关联状态" :disabled="reportHistoryLoading" @change="loadReportHistory()">
          <el-option label="全部状态" value="all" />
          <el-option label="待关联" value="pending" />
          <el-option label="已关联" value="linked" />
        </el-select>
        <el-button native-type="submit" :loading="reportHistoryLoading">搜索</el-button>
      </form>
      <el-table :data="reportHistory" v-loading="reportHistoryLoading" empty-text="暂无报告">
        <el-table-column prop="created_at" label="时间" min-width="145" />
        <el-table-column prop="patient_name" label="姓名" min-width="90" />
        <el-table-column prop="final_diagnosis" label="筛查摘要" min-width="160" />
        <el-table-column label="病历状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.state === 'linked' ? 'success' : row.state === 'pending' ? 'warning' : 'info'">
              {{ {linked: '已关联', pending: '待关联', archive: '存档'}[row.state] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="155">
          <template #default="{ row }">
            <el-button link :loading="openingReportId === row.report_id" @click="openHistoricalEvidence(row.report_id)">打开报告</el-button>
            <el-button link @click="exportPDF(row.report_id)">导出 PDF</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-if="reportHistoryTotal > 10" class="history-pagination" layout="total, prev, pager, next"
        :disabled="reportHistoryLoading" :current-page="reportHistoryPage" :page-size="10"
        :total="reportHistoryTotal" @current-change="loadReportHistory" />
    </el-dialog>
    <el-dialog v-model="md_resultFormVisible" title="筛查证据工作台" width="min(1020px, 95vw)">
      <EvidenceWorkbench
        v-if="md_resultFormVisible && evidenceReport"
        :key="evidenceReport.report_id"
        :evidence="evidence"
        :image="submittedImage"
        :image-info="evidenceReport.image_info"
        :heatmap="evidenceReport.heatmap_image"
        :candidate-image="evidenceReport.candidate_image || ''"
        :attention-image="evidenceReport.attention_image || ''"
        :complaint="evidenceReport.symptoms_text"
        :patient-history="evidenceReport.patient_history || ''"
        :warning="evidenceWarning"
        :elapsed="localElapsed"
        :cloud-available="cloudAvailable"
        :cloud-configured="cloudConfigured"
        :cloud-authorized="cloudAuthorized"
        :publication="publication"
        :review="reviewResult"
        :review-mode="reviewMode"
        :saved-reviews="savedReviews"
        :pending-mode="pendingMode"
        :review-stage="reviewStage"
        :reconnect-mode="reviewReconnectMode"
        @review="requestEvidenceReview"
        @view-review="viewSavedReview"
        @reconnect="watchReview(evidenceReport.report_id, reviewReconnectMode)"
      />
      <template #footer>
        <el-button @click="md_resultFormVisible=false">关闭</el-button>
        <el-button v-if="evidenceReport" type="primary" @click="viewFullReport">{{ publication ? '查看正式报告' : '填写医师结论并发布' }}</el-button>
      </template>
    </el-dialog>

<el-dialog v-model="md_fullReportVisible" :title="publication ? '正式报告' : '筛查报告草稿'" width="85%" :close-on-click-modal="false">
    <div id="report-content" style="padding: 30px; background: white; font-family: '宋体', serif; max-height: 70vh; overflow-y: auto;">
        <!-- 报告头部 -->
        <div style="text-align: center; border-bottom: 2px solid #333; padding-bottom: 15px;">
            <h2 style="margin: 0;">{{ publication ? '医师正式报告' : 'AI 辅助筛查报告（草稿）' }}</h2>
            <p>{{ publication ? `已发布第 ${publication.version} 版` : '尚未发布，医生确认结论后患者方可查看' }}</p>
            <p style="color: #666; margin: 5px 0;">
                报告编号: {{ md_reportData.report_id }} | 
                生成时间: {{ md_reportData.created_at }}
            </p>
        </div>
        
        <!-- 患者信息 -->
        <div style="margin: 15px 0; display: flex; gap: 20px; flex-wrap: wrap; padding: 10px; background: #f8f9fa; border-radius: 6px;">
            <span><strong>患者姓名：</strong>{{ md_reportData.patient_name }}</span>
            <span><strong>性别：</strong>{{ md_reportData.patient_sex }}</span>
            <span><strong>年龄：</strong>{{ /^\d+$/.test(md_reportData.patient_age) ? md_reportData.patient_age + ' 岁' : md_reportData.patient_age || '待填写' }}</span>
        </div>
        
        <!-- 医生信息 -->
        <div style="margin: 15px 0; display: flex; gap: 20px; flex-wrap: wrap; padding: 10px; background: #e8f5e9; border-radius: 6px;">
            <span><strong>报告医生：</strong>{{ md_reportData.doctor_name }}</span>
            <span><strong>所属医院：</strong>{{ md_reportData.doctor_hospital || '未填写' }}</span>
            <span><strong>科室：</strong>{{ md_reportData.doctor_department || '未填写' }}</span>
            <span><strong>联系电话：</strong>{{ md_reportData.doctor_phone || '未填写' }}</span>
        </div>
        
        <!-- 1. 影像分析 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px;">
            <h4 style="margin-top: 0;">1. 影像分析结果</h4>
            <div style="display: flex; gap: 20px; flex-wrap: wrap;">
                <div style="flex: 1; min-width: 200px;">
                    <p><strong>影像类型：</strong>{{ md_reportData.image_type }}</p>
                    <p v-if="md_reportData.image_info" :title="md_reportData.image_info.sha256">
                        <strong>文件指纹：</strong>{{ md_reportData.image_info.sha256.slice(0,12) }}
                        · {{ md_reportData.image_info.width }} × {{ md_reportData.image_info.height }}
                    </p>
                    <p><strong>ResNet18 模型分数：</strong>{{ md_reportData.resnet_score ?? '未分析' }}</p>
                    <p><strong>病变位置：</strong>{{ md_reportData.lesion_location }}</p>
                    <p><strong>影像表现：</strong>{{ md_reportData.image_findings }}</p>
                </div>
                <div style="flex: 1; min-width: 200px; text-align: center;" v-if="md_reportData.image_preview || md_reportData.heatmap_image">
                    <el-image :src="md_reportData.image_preview || md_reportData.heatmap_image" style="max-height: 320px; max-width: 100%; border: 1px solid #ddd; border-radius: 4px;" fit="contain"/>
                    <p style="font-size: 12px; color: #666;">{{ md_reportData.image_preview ? '实际上传影像的本地预览' : '定位区域图' }}</p>
                    <el-image v-if="md_reportData.image_preview && md_reportData.heatmap_image" :src="md_reportData.heatmap_image" style="max-height: 320px; max-width: 100%;" fit="contain"/>
                    <p v-if="md_reportData.image_preview && md_reportData.heatmap_image">YOLO 待复核区域</p>
                </div>
            </div>
        </div>
        
        <!-- 2. 症状解析 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px;">
            <h4 style="margin-top: 0;">2. 症状描述解析</h4>
            <p><strong>主诉：</strong>{{ md_reportData.symptoms_text }}</p>
            <p v-if="md_reportData.patient_history" style="white-space: pre-wrap"><strong>患者健康史：</strong>{{ md_reportData.patient_history }}</p>
            <p><strong>提取症状：</strong>{{ md_reportData.extracted_symptoms }}</p>
        </div>
        
        <!-- 3. 诊断结论 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px; background: #f0f7ff;">
            <h4 style="margin-top: 0;">3. AI 筛查记录</h4>
            <p><strong>本地摘要：</strong>{{ md_reportData.final_diagnosis }}</p>
            <p><strong>严重程度：</strong>
                <el-tag :type="md_reportData.severity === 'HIGH' ? 'danger' : md_reportData.severity === 'MEDIUM' ? 'warning' : 'info'">
                    {{ md_reportData.severity_display || md_reportData.severity }}
                </el-tag>
            </p>
            <p><strong>筛查依据：</strong>{{ md_reportData.reasoning }}</p>
        </div>
        
        <!-- 4. 处理建议 -->
        <div style="margin: 15px 0; border: 1px solid #ddd; padding: 15px; border-radius: 6px;">
            <h4 style="margin-top: 0;">4. 处理建议</h4>
            <ul style="padding-left: 20px;">
                <li v-for="(item, index) in md_reportData.advice_list" :key="index">{{ item }}</li>
            </ul>
        </div>
        
        <section class="record-link" aria-label="人工复核与发布">
            <h4>医师复核与发布</h4>
            <div v-if="publication" class="published-conclusion">
              <p><strong>已发布结论：</strong>{{ publication.conclusion }}</p>
              <p><strong>医师建议：</strong>{{ publication.advice || '未填写' }}</p>
            </div>
            <p v-if="linkedRecord">
                <router-link :to="{name: 'MedicalRecordInner', query: {medrecId: linkedRecord.medrec_id}}">打开已关联病历</router-link>
            </p>
            <template v-if="canAssociate">
                <p v-if="publication">已发布第 {{ publication.version }} 版，修订会保留历史版本。</p>
                <p v-if="linkPatientId"><strong>关联患者：</strong>{{ linkPatientName || md_reportData.patient_name }}（{{ linkPatientId }}）</p>
                <el-button v-if="!publication && !md_reportData.assigned_patient_id" type="primary" plain @click="openPatientPicker('publish')">{{ linkPatientId ? '更换关联患者' : '选择关联患者' }}</el-button>
                <label>医师确认结论</label>
                <el-input v-model="doctorConclusion" type="textarea" :rows="3" maxlength="4000" placeholder="人工核对后填写正式结论" @input="linkConfirmed=false" />
                <label>医师建议</label>
                <el-input v-model="doctorAdvice" type="textarea" :rows="3" maxlength="4000" placeholder="填写面向患者的建议" @input="linkConfirmed=false" />
                <el-checkbox v-model="linkConfirmed">已复核报告并核对患者身份</el-checkbox>
                <el-button type="primary" :loading="linkSaving" :disabled="!linkConfirmed || !linkPatientId.trim() || !doctorConclusion.trim()" @click="linkReport">{{ publication ? '发布修订版' : '发布报告并关联病历' }}</el-button>
            </template>
            <p v-else>该报告为存档，可查看内容和导出 PDF。</p>
        </section>
        <!-- 签名 -->
        <div style="margin-top: 30px; text-align: right; border-top: 1px solid #ddd; padding-top: 15px;">
            <p>报告医生签名：______________ &nbsp;&nbsp; 日期：______________</p>
            <p style="font-size: 12px; color: #999;">* 本报告由AI辅助生成，仅供参考，请以临床医生判断为准</p>
        </div>
    </div>
    
    <template #footer>
        <el-button @click="md_fullReportVisible=false; md_resultFormVisible=true">返回分析结果</el-button>
        <el-button type="primary" @click="exportPDF()">📥 导出PDF</el-button>
    </template>
</el-dialog>

  </div>
</template>
<style scoped>
.screening-history { margin: 1rem; }
.history-filters { display: grid; grid-template-columns: minmax(0, 1fr) 8rem auto; gap: .5rem; margin-bottom: .8rem; }
.history-pagination { margin-top: .8rem; }
.record-link { margin: 1rem 0; padding: 1rem; border: 1px solid #d8e4e8; border-radius: .5rem; }
.header-nowrap { white-space: nowrap; }
.usage-role { display: flex; align-items: baseline; gap: .15rem; line-height: 1.55; }
.usage-role .el-icon { flex-shrink: 0; }
.patient-info { display: flex; flex-wrap: wrap; align-items: flex-end; gap: .85rem 1rem; box-sizing: border-box; width: 100%; margin-bottom: 1rem; padding: .85rem 1rem 1rem; background-color: #fff; border-radius: .65rem; }
.patient-field { display: flex; flex-direction: column; flex: 1 1 7rem; min-width: 0; gap: .4rem; }
.patient-field-name { flex: 2.4 1 15rem; }
.patient-field label { color: #334155; font-size: .85rem; font-weight: 600; }
.patient-field-control { width: 100%; }
.patient-lookup { flex: 1 1 100%; display:grid; gap:.45rem; min-width:0; }
.patient-lookup label,.record-link label { font-weight:600; }
.patient-lookup small { color:#475569; white-space:pre-wrap; overflow-wrap:anywhere; }
.record-link { display:grid; gap:.7rem; }
.image-quality { padding:.55rem; background:#eef4f7; border-radius:5px; font-size:.8rem; line-height:1.4; color:#2f4554; }
.image-quality.error { color:#a32b2b; background:#fff0ee; }
.image-source-section { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 1rem; margin: .5rem 0 0 1rem; }
.image-source-controls { flex: 1 1 17rem; min-width: 0; max-width: 24rem; }
.image-source-heading { font-family: HPHS, sans-serif; margin: .25rem 0 .65rem; }
.image-source-actions { display: flex; flex-wrap: wrap; gap: .5rem; }
.image-source-actions .el-button { margin: 0; min-height: 36px; padding: .45rem .75rem; }
.image-source-actions .el-icon, .image-analyze-button .el-icon { margin-right: .35rem; }
.image-source-meta { display: flex; align-items: center; gap: .5rem; min-height: 2rem; margin-top: .35rem; color: #4b5563; font-size: .75rem; }
.image-source-meta span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.image-analyze-button { width: 100%; margin-top: .8rem; }
.image-source-preview { flex: 0 1 9rem; width: 9rem; aspect-ratio: 1; display: grid; place-items: center; overflow: hidden; border: 1px dashed #aeb9c6; border-radius: 8px; background-color: #f8fafc; color: #64748b; font-size: .85rem; }
.image-source-preview.has-image { border-style: solid; background-color: #1e2630; }
.image-source-preview .el-image { width: 100%; height: 100%; }
@font-face 
{
  font-family: font01;
  src: url("/fonts/font01.woff");
}
@font-face {
  font-family: HPHS;
  src: url("/fonts/HPHS.woff");
}
@font-face
{
  font-family: ubuntu;
  src:url("/fonts/ubuntu.woff2");
}
@font-face {
  font-family: xinwei;
  src: url("/fonts/xinwei.woff");
}
#MultimodalDiagnosis-elHeader
{
  height: 5rem;
  color: white;
  background-image:linear-gradient(to right, rgb(0, 135, 255), rgb(0, 0, 108));
  box-shadow: 0 0.35rem 0.35rem 0 rgba(0,0,0,0.5);
  border-radius: 0 0 10px 10px;
}
#MultimodalDiagnosis-elHeader-title01
{
  font-family: xinwei ,serif;
  padding-top: 0.75rem;
  padding-left: 1.5rem;
  font-size: 2.7rem;
  display: flex;
}
#MultimodalDiagnosis-elHeader-title02
{
  font-family: HPHS,serif;
  font-size: 1.3rem;
  padding-top: 0.3rem;
  padding-left: 1.35rem;
  font-style: italic;
  color: rgb(180, 255, 255);
  text-shadow: 1px 1px black;
  flex-grow: 14;
}
#MultimodalDiagnosis-elHeader-title03
{
  flex-grow: 1;
  text-shadow: 2px 2px black;
  display: flex;
  align-items: center;
}
#MultimodalDiagnosis-elHeader-title04
{
  font-size: 0.9rem;
  font-family: ubuntu,serif;
  color: rgb(100, 255, 255);
  text-shadow: 1px 1px black;
}
#MultimodalDiagnosis-common-layout
{
  width:100%;
  height: 100%;
}
#MultimodalDiagnosis-Label01
{
  font-size: 0.8rem;
}
@media screen and (max-width:40rem)
{
  #MultimodalDiagnosis-elHeader
  {
    height: 5rem;
  }
  #MultimodalDiagnosis-elHeader-title01
  {
    padding-top: 0.4rem;
    font-size: 1.85rem;
    padding-left: 0;
    display: block;
  }
  #MultimodalDiagnosis-elHeader-title02
  {
    font-size: 1rem;
    padding-top: 0.2rem;
    text-align: center;
  }
  #MultimodalDiagnosis-elHeader-title03
  {
    text-align: center;
    display: block;
  }
  #MultimodalDiagnosis-elHeader-title04
  {
    display: none;
  }
}
</style>
