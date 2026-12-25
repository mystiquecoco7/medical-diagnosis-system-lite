/*
 - Copyright (c) 2023~2025 DuYu (202103180009@stu.qlu.edu.cn, https://github.com/duyu09/MMADS-System), Faculty of Computer Science and Technology, Qilu University of Technology (Shandong Academy of Sciences)
 - 该文件为“智能多模态辅助诊疗MMADS”智慧医疗系统API JS文件。该文件为MMADS系统的重要组成部分。
 - 创建日期：2025年02月22日
 - 修改日期：2025年06月05日
*/
import axios from "axios";
import { errHandle, msgHandle } from "@/utils/tools";
const baseURL = import.meta.env.VITE_API_BASE_URL || '/api';
export
{
    loginVerification, register, setToken, getToken, removeToken, setCookie, getCookie, removeCookie, convertBlobToBase64,
    getUserAvatar, getUserInfo, modifyUserInfo, modifyUserAvatar, modifyUserPassword, getMailList, getMailList_Reverse,
    deleteMailItem, addMailItem, multimodalDiagnosisSubmitTask, multimodalDiagnosisGetStatus, getCurrentTime,
    getImportantList, addImportantItem, deleteImportantItem, finishImportantItem, llmInferenceGetStatus, llmInferenceSubmitTask,
    saveLlmSession, getLlmSession, getLlmSessionList, deleteLlmSession, addForum, getForumList, deleteForum,
    modifyForumType, sendPost, getPostList, getPostContent, praisePost, deletePost, getForumInfo, exportChatToPDF, sendEmail,
    tsbbModelSubmitTask, tsbbInferenceGetStatus,
    createKnowledgeEntity, searchKnowledgeEntities, downloadKnowledgeEntity, favoriteKnowledgeEntity, unfavoriteKnowledgeEntity, getUserFavorites, searchKnowledgePieces,  // 知识库管理相关API
    getMedicalRecords, getMedicalRecord, createMedicalRecord, updateMedicalRecord, deleteMedicalRecord,  // 病历管理相关API
    adminGetUsers, adminBanUser, adminDeletePostPermanently,
    adminGetAllPosts, adminGetPendingProfileChanges, adminApproveProfileChange, adminRejectProfileChange,
    adminGetAllForums, adminDeleteForum,  // 管理员相关API
    adminGetSystemLog,  // 管理员查看系统日志
    aiDiagnosis, drugRecommendation, exportReportPDF, getDiagnosisReports, getDiagnosisReportEvidence, associateDiagnosisReport, confirmDiagnosisGuidance, searchKnownPatients, queueDiagnosisReview, followDiagnosisReview, logout,
    clinicalGet, clinicalPost,
}

function convertBlobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onloadend = () => {
        resolve(reader.result);
      };
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });
}

function setCookie(key, value){
    sessionStorage.setItem(key, value);
}

function getCookie(key){
    return sessionStorage.getItem(key);
}

// 写入token到cookie,成功返回0，失败返回1.
function setToken(token)
{
    if(token==undefined){
        errHandle("身份验证出现了错误。");
        return 1;
    }
    else{
        sessionStorage.setItem("token",token);
        return 0;
    }
}

// 从cookie里删除键key
function removeCookie(key){
    sessionStorage.removeItem(key);
    document.cookie = key + "=; Path=/; Max-Age=0; SameSite=Lax";
}

function removeToken(){
    sessionStorage.removeItem("token");
}

// 从cookie里读取token, 成功返回token,失败弹窗，并跳转至登录页。
function getToken()
{
    const token=sessionStorage.getItem("token");
    if(token==undefined || token==""){
        errHandle("您尚未登录或您的登录状态已过期。");
        // msgHandle("您尚未登录或您的登录状态已过期。");
        setTimeout(()=>{},1500);
        //跳转至登录页面。
        window.location.href = "/Login";
        return undefined;
    }
    else return "Bearer " + token;
}

// 01.用户登录
function loginVerification(userLoginKey, userLoginKeyType, userPassword)
{
    return axios.post(baseURL+'/loginVerification',{
        'userLoginKey': userLoginKey,
        'userLoginKeyType': userLoginKeyType,
        'userPassword': userPassword
    });
};

async function register(data)
{
    const mismatch = '当前后端版本不支持患者与医师分开注册，请重新启动后端服务。';
    const { data: capabilities } = await axios.get(baseURL + '/registrationCapabilities').catch(() => {
        throw new Error(mismatch);
    });
    if (!capabilities?.roles?.includes(data.role) || capabilities.doctorRequiresApproval !== true || capabilities.profileSetupRequired !== true) {
        throw new Error(mismatch);
    }
    return axios.post(baseURL + '/register', data);
}

function logout() {
    const token = sessionStorage.getItem('token');
    return axios.post(baseURL + '/logout', {}, {headers: {'Authorization': token ? 'Bearer ' + token : ''}})
        .finally(() => { removeToken(); removeCookie('userId'); removeCookie('role'); });
}

function getDiagnosisReports(filters = {}) {
    return axios.post(baseURL + '/getDiagnosisReports', filters, {headers: {'Authorization': getToken()}});
}

function getDiagnosisReportEvidence(reportId) {
    return axios.post(baseURL + '/getDiagnosisReportEvidence', {reportId}, {headers: {'Authorization': getToken()}});
}

function associateDiagnosisReport(reportId, patientId, review) {
    return axios.post(baseURL + '/associateDiagnosisReport', {reportId, patientId, ...review}, {headers: {'Authorization': getToken()}});
}

function confirmDiagnosisGuidance(reportId, conclusion, expectedVersion) {
    return axios.post(baseURL + '/confirmDiagnosisGuidance', {reportId, conclusion, expectedVersion},
        {headers: {'Authorization': getToken()}});
}
function clinicalGet(path, params = {}) {
    return axios.get(baseURL + '/clinical/' + path, {params, headers: {'Authorization': getToken()}});
}

function clinicalPost(path, data = {}) {
    return axios.post(baseURL + '/clinical/' + path, data, {headers: {'Authorization': getToken()}});
}

function searchKnownPatients(query) {
    return axios.post(baseURL + '/searchKnownPatients', {query}, {headers: {'Authorization': getToken()}});
}

function queueDiagnosisReview(reportId, mode) {
    return axios.post(baseURL + '/diagnosisReviewJobs', {reportId, mode, consentAccepted: true},
        {headers: {'Authorization': getToken()}});
}

async function followDiagnosisReview(reportId, mode, signal, onState) {
    const path = `/diagnosisReviewJobs/${encodeURIComponent(reportId)}/${mode}/events`;
    const response = await fetch(baseURL + path, {
        headers: {'Authorization': getToken(), 'Accept': 'text/event-stream'},
        cache: 'no-store',
        signal,
    });
    if (!response.ok || !response.body || !response.headers.get('content-type')?.includes('text/event-stream')) {
        throw new Error('无法连接复核进度');
    }
    for await (const state of readSseData(response)) {
        onState(state);
        if (state.status !== 'running') return;
    }
    throw new Error('复核进度连接已关闭');
}

async function* readSseData(response) {
    let pending = '';
    for await (const chunk of response.body.pipeThrough(new TextDecoderStream())) {
        pending += chunk;
        const lines = pending.split('\n');
        pending = lines.pop();
        for (const line of lines) {
            if (!line.startsWith('data:')) continue;
            yield JSON.parse(line.slice(5));
        }
    }
}

function downloadResponse(response, filename) {
    const url = URL.createObjectURL(response.data);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function exportReportPDF(reportId, version, audience) {
    const response = await axios.post(baseURL + '/exportReportPDF', {reportId, version, audience}, {
        headers: {'Authorization': getToken()}, responseType: 'blob',
    });
    if (response.data.type !== 'application/pdf' || await response.data.slice(0, 4).text() !== '%PDF') {
        throw new Error('服务器未返回有效的 PDF');
    }
    downloadResponse(response, '报告_' + reportId + (version ? '_v' + version : '') + '.pdf');
}

// 03.获取用户头像
function getUserAvatar(aimUserId)
{
    return axios.post(baseURL+'/getUserAvatar',{
        'userId': aimUserId,
    },{headers: {'Authorization': getToken()}})
}

// 04.获取用户基本信息
function getUserInfo(aimUserId) {
    return axios.post(baseURL+'/getUserInfo',{
        'userId': aimUserId
    },{headers: {'Authorization': getToken()}});
}

// 05.修改用户基本信息（不包括密码修改与头像更换）
function modifyUserInfo(data)
{
    return axios.post(baseURL+'/modifyUserInfo', data, {headers: {'Authorization': getToken()}});
}

// 06.修改用户头像
function modifyUserAvatar(userAvatar)
{
    return axios.post(baseURL+'/modifyUserAvatar',{
        'userAvatar': userAvatar
    },{headers: {'Authorization': getToken()}});
}

// 07.修改用户密码
function modifyUserPassword(userOldPassword, userNewPassword)
{
    return axios.post(baseURL+'/modifyUserPassword',{
        'userOldPassword': userOldPassword,
        'userNewPassword': userNewPassword
    },{headers: {'Authorization': getToken()}});
}

// 08. 获取留言列表（读取别人发给自己的留言）
function getMailList()
{
    return axios.post(baseURL+'/getMailList',{
        'mode': 1,
    },{headers: {'Authorization': getToken()}});
}

// 09. 获取留言列表（读取自己发给别人的留言）
function getMailList_Reverse()
{
    return axios.post(baseURL+'/getMailList',{
        'mode': 0,
    },{headers: {'Authorization': getToken()}});
}

// 10. 删除留言
function deleteMailItem(mailItemId)
{
    return axios.post(baseURL+'/deleteMailItem',{
        'mailItemId': mailItemId,
    },{headers: {'Authorization': getToken()}});
}

// 11. 发送留言
function addMailItem(mailItemContent, mailItemReceiverUserId)
{
    return axios.post(baseURL+'/addMailItem',{
        'mailItemContent': mailItemContent,
        'mailItemReceiverUserId': mailItemReceiverUserId
    },{headers: {'Authorization': getToken()}});

}

function multimodalDiagnosisSubmitTask(data, onProgress, signal) {
    if (onProgress) return streamScreening(data, onProgress, signal);
    return axios.post(baseURL + '/multimodalDiagnosisSubmitTask', data, {
        headers: { 'Authorization': getToken() }
    });
}

async function streamScreening(data, onProgress, signal) {
    const response = await fetch(baseURL + '/multimodalDiagnosisSubmitTask/events', {
        method: 'POST',
        headers: {'Authorization': getToken(), 'Content-Type': 'application/json', 'Accept': 'text/event-stream'},
        body: JSON.stringify(data),
        cache: 'no-store',
        signal,
    });
    if (!response.ok) {
        const error = await response.json().catch(() => null);
        throw new Error(typeof error?.detail === 'string' ? error.detail : '无法启动分析');
    }
    if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) {
        throw new Error('服务器未返回筛查进度');
    }
    for await (const event of readSseData(response)) {
        if (event.result) return {data: event.result};
        if (event.stage) onProgress(event);
    }
    throw new Error('分析连接已中断，请先到历史报告查看是否已保存');
}

// 13. 多模态辅诊-查询任务状态
function multimodalDiagnosisGetStatus(taskId)
{
    return axios.post(baseURL+'/multimodalDiagnosisGetStatus',{
        'taskId': taskId
    },{headers: {'Authorization': getToken()}});
}


// 14. 获取服务器当前时间戳（以秒为单位，Unix时间戳）
function getCurrentTime() 
{
    return axios.post(baseURL+'/getCurrentTime');
}


// 15. 获取用户医疗事项列表
function getImportantList()
{
    const userId = getCookie('userId') || '';
    return axios.post(baseURL+'/getImportantList',{
        userId: userId
    },{headers: {'Authorization': getToken()}});
}

// 16. 添加诊疗事项
function addImportantItem(listItemContent, listItemTimeMode, listItemTimeWeek, listItemStartTime, listItemEndTime, listItemPriority, listItemIsFinished)
{
    const userId = getCookie('userId') || '';
    return axios.post(baseURL+'/addImportantItem',{
        'userId': userId,
        'listItemContent': listItemContent,
        'listItemTimeMode': listItemTimeMode,
        'listItemTimeWeek': listItemTimeWeek,
        'listItemStartTime': listItemStartTime,
        'listItemEndTime': listItemEndTime,
        'listItemPriority': listItemPriority,
        'listItemIsFinished': listItemIsFinished
    },{headers: {'Authorization': getToken()}});
}

// 17. 删除诊疗事项
function deleteImportantItem(listItemId)
{
    const userId = getCookie('userId') || '';
    return axios.post(baseURL+'/deleteImportantItem',{
        'userId': userId,
        'listItemId': listItemId
    },{headers: {'Authorization': getToken()}});
}

// 18. 标记医疗事项是否完成
function finishImportantItem(listItemId, listItemIsFinished)
{
    const userId = getCookie('userId') || '';
    return axios.post(baseURL+'/finishImportantItem',{
        'userId': userId,
        'listItemId': listItemId,
        'listItemIsFinished': listItemIsFinished
    },{headers: {'Authorization': getToken()}});
}

// 19. 提交大语言模型(MMADS-3B-Chat)推理任务
function llmInferenceSubmitTask(context, prompt)
{
    return axios.post(baseURL+'/llmInferenceSubmitTask',{
        'context': context,
        'prompt': prompt
    },{headers: {'Authorization': getToken()}});
}

// 20. 获取大语言模型推理任务状态
function llmInferenceGetStatus(taskId)
{
    return axios.post(baseURL+'/llmInferenceGetStatus',{
        'taskId': taskId
    },{headers: {'Authorization': getToken()}});
}

// 21. 保存MMADS大语言模型会话
function saveLlmSession(sessionId, sessionContent, isSessionDM)
{
    return axios.post(baseURL+'/saveLlmSession',{
        'sessionId': sessionId,
        'sessionContent': sessionContent,
        'isSessionDM': isSessionDM
    },{headers: {'Authorization': getToken()}});
}

// 22. 获取指定ID的MMADS大语言模型会话内容
function getLlmSession(sessionId)
{
    return axios.post(baseURL+'/getLlmSession',{
       'sessionId': sessionId
    },{headers: {'Authorization': getToken()}});
}

// 23. 获取指定用户的MMADS大语言模型会话列表
function getLlmSessionList(isSessionDM)
{
    return axios.post(baseURL+'/getLlmSessionList',{
      'isSessionDM': isSessionDM
    },{headers: {'Authorization': getToken()}});
}

// 24. 删除指定ID的MMADS大语言模型会话（数据库级真删除）
function deleteLlmSession(sessionId)
{
    return axios.post(baseURL+'/deleteLlmSession',{
      'sessionId': sessionId
    },{headers: {'Authorization': getToken()}});
}

// 25. 创建论坛（论坛列表的“增”操作）
function addForum(forumName, forumType, forumPermission, userId)
{
    return axios.post(baseURL+'/addForum',{
        'forumName': forumName,
        'forumType': forumType,
        'forumPermission': forumPermission,
        'userId': userId
    },{headers: {'Authorization': getToken()}});
}

// 26. 获取论坛列表（论坛列表的“查”操作）
function getForumList(forumType, forumPermission)
{
    return axios.post(baseURL+'/getForumList',{
        'forumType': forumType,
        'forumPermission': forumPermission
    },{headers: {'Authorization': getToken()}});
} 

// 27. 修改论坛类型（论坛列表的“改”操作）
function modifyForumType(forumId, forumType)
{
    return axios.post(baseURL+'/modifyForumType',{
        'forumId': forumId,
        'forumType': forumType
    },{headers: {'Authorization': getToken()}});
}

// 28. 删除论坛（论坛列表的“删”操作）
function deleteForum(forumId)
{
    return axios.post(baseURL+'/deleteForum',{
        'forumId': forumId
    },{headers: {'Authorization': getToken()}});
}

// 29. 在论坛发布帖子
function sendPost(forumId, postContent, postImagesBase64List, userId)
{
    return axios.post(baseURL+'/sendPost',{
        'forumId': forumId,
        'postContent': postContent,
        'postImagesBase64List': postImagesBase64List,
        'userId': userId
    },{headers: {'Authorization': getToken()}});
}

// 30. 获取指定论坛的帖子列表
function getPostList(forumId)
{
    return axios.post(baseURL+'/getPostList',{
        'forumId': forumId
    },{headers: {'Authorization': getToken()}});
}

// 31. 获取指定帖子ID的具体内容
function getPostContent(postId)
{
    return axios.post(baseURL+'/getPostContent',{
        'postId': postId
    },{headers: {'Authorization': getToken()}});
}

// 32. 给指定帖子点赞
function praisePost(postId)
{
    return axios.post(baseURL+'/praisePost',{
        'postId': postId
    },{headers: {'Authorization': getToken()}});
}

// 33. 删除帖子
function deletePost(postId)
{
    return axios.post(baseURL+'/deletePost',{
        'postId': postId
    },{headers: {'Authorization': getToken()}});
}

// 34. 获取指定Id的论坛信息元数据
function getForumInfo(forumId)
{
    return axios.post(baseURL+'/getForumInfo',{
        'forumId': forumId
    },{headers: {'Authorization': getToken()}});
}

// 35. 导出聊天记录到PDF
function exportChatToPDF(sessionId)
{
    return axios.post(baseURL+'/exportChatToPDF',{
        'sessionId': sessionId
    },{headers: {'Authorization': getToken()}, responseType: 'blob'});
}

// 36. 发送邮件
function sendEmail(content, receiver, subject)
{
    const userId = getCookie('userId') || '';
    return axios.post(baseURL+'/sendEmail',{
        'userId': userId,
        'content': content,
        'receiver': receiver,
        'subject': subject
    },{headers: {'Authorization': getToken()}});
}

// 37. 提交判敛任务或时序预测模型推理任务
function tsbbModelSubmitTask(taskType, taskLanguage, taskData)
{
    return axios.post(baseURL+'/tsbbModelSubmitTask',{
        'taskType': taskType,
        'taskLanguage': taskLanguage,
        'taskData': taskData
    },{headers: {'Authorization': getToken()}});
}

// 38. 判敛/时序预测任务状态查询
function tsbbInferenceGetStatus(taskId)
{
    return axios.post(baseURL+'/tsbbInferenceGetStatus',{
        'taskId': taskId
    },{headers: {'Authorization': getToken()}});
}

// 39. 创建知识实体
function createKnowledgeEntity(keName, keAbstract, fileContent, fileType) {
    return axios.post(baseURL + '/knowledge/create', {
        keName: keName,
        keAbstract: keAbstract,
        fileContent: fileContent,
        fileType: fileType
    }, {headers: {'Authorization': getToken()}});
}

// 40. 搜索知识实体
function searchKnowledgeEntities(keyword) {
    return axios.post(baseURL + '/knowledge/search', {
        keyword: keyword
    }, {
        headers: {
            'Authorization': getToken()
        }
    });
}

// 41. 下载知识实体文件
async function downloadKnowledgeEntity(keId) {
    const response = await axios.get(baseURL + '/knowledge/download/' + encodeURIComponent(keId), {
        headers: {'Authorization': getToken()}, responseType: 'blob',
    });
    const filename = response.headers['content-disposition']?.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
    downloadResponse(response, filename ? decodeURIComponent(filename) : '资料');
}

// 42. 收藏知识实体
function favoriteKnowledgeEntity(keId) {
    return axios.post(baseURL + '/knowledge/favorite', {
        keId: keId
    }, {
        headers: {
            'Authorization': getToken()
        }
    });
}

function unfavoriteKnowledgeEntity(keId) {
    return axios.post(baseURL + '/knowledge/unfavorite', {keId}, {headers: {'Authorization': getToken()}});
}

// 43. 获取用户收藏的知识实体
function getUserFavorites() {
    return axios.get(baseURL + '/knowledge/favorites', {
        headers: {
            'Authorization': getToken()
        }
    });
}

// 44. 搜索知识实体片段
function searchKnowledgePieces(keId, queryText, topK = 3) {
    return axios.post(baseURL + '/knowledge/search_pieces', {
        keId: keId,
        queryText: queryText,
        topK: topK
    }, {
        headers: {
            'Authorization': getToken()
        }
    });
}

// 45. 获取用户相关的病历列表
function getMedicalRecords({includeScreening = false} = {}) {
    const userId = getCookie('userId') || '';
    return axios.post(baseURL + '/getMedicalRecords', {
        userId: userId,
        includeScreening
    }, {
        headers: {
            'Authorization': getToken()
        }
    });
}

// 46. 获取指定病历详情
function getMedicalRecord(medrecId) {
    return axios.post(baseURL + '/getMedicalRecord', {
        medrecId: medrecId
    }, {
        headers: {
            'Authorization': getToken()
        }
    });
}

// 47. 创建病历（仅医师可用）
function createMedicalRecord(medrecPatientId, medrecAbstract, medrecState, medrecContent) {
    const userId = getCookie('userId') || '';
    return axios.post(baseURL + '/createMedicalRecord', {
        userId: userId,
        medrecPatientId: medrecPatientId,
        medrecAbstract: medrecAbstract,
        medrecState: medrecState,
        medrecContent: medrecContent
    }, {
        headers: {
            'Authorization': getToken()
        }
    });
}

// 48. 更新病历（仅负责医师可用）
function updateMedicalRecord(medrecId, medrecAbstract, medrecState, medrecContent) {
    const userId = getCookie('userId') || '';
    return axios.post(baseURL + '/updateMedicalRecord', {
        userId: userId,
        medrecId: medrecId,
        medrecAbstract: medrecAbstract,
        medrecState: medrecState,
        medrecContent: medrecContent
    }, {
        headers: {
            'Authorization': getToken()
        }
    });
}

// 48.5 删除病历
function deleteMedicalRecord(medrecId) {
    const userId = getCookie('userId') || '';
    return axios.post(baseURL + '/deleteMedicalRecord', {
        userId: userId,
        medrecId: medrecId
    }, {
        headers: {
            'Authorization': getToken()
        }
    });
}

// 49. 管理员获取用户列表
function adminGetUsers(adminId, keyword) {
    return axios.post(baseURL + '/admin/getUsers', {
        adminId: adminId,
        keyword: keyword || ''
    }, {headers: {'Authorization': getToken()}});
}

// 50. 管理员封禁/解封用户
function adminBanUser(adminId, targetUserId, action) {
    return axios.post(baseURL + '/admin/banUser', {
        adminId: adminId,
        targetUserId: targetUserId,
        action: action  // "ban" or "unban"
    }, {headers: {'Authorization': getToken()}});
}

// 51. 管理员获取待审核帖子
function adminDeletePostPermanently(adminId, postId) {
    return axios.post(baseURL + '/admin/deletePostPermanently', {
        adminId: adminId,
        postId: postId
    }, {headers: {'Authorization': getToken()}});
}

// 55. 管理员获取所有帖子（含审核状态）
function adminGetAllPosts(adminId) {
    return axios.post(baseURL + '/admin/getAllPosts', {
        adminId: adminId
    }, {headers: {'Authorization': getToken()}});
}

// 56. 管理员获取待审核个人信息修改
function adminGetPendingProfileChanges(adminId) {
    return axios.post(baseURL + '/admin/getPendingProfileChanges', {
        adminId: adminId
    }, {headers: {'Authorization': getToken()}});
}

// 57. 管理员审核通过个人信息修改
function adminApproveProfileChange(adminId, requestId) {
    return axios.post(baseURL + '/admin/approveProfileChange', {
        adminId: adminId,
        requestId: requestId
    }, {headers: {'Authorization': getToken()}});
}

// 58. 管理员拒绝个人信息修改
function adminRejectProfileChange(adminId, requestId) {
    return axios.post(baseURL + '/admin/rejectProfileChange', {
        adminId: adminId,
        requestId: requestId
    }, {headers: {'Authorization': getToken()}});
}

// 59. 管理员获取所有论坛
function adminGetAllForums(adminId) {
    return axios.post(baseURL + '/admin/getAllForums', {
        adminId: adminId
    }, {headers: {'Authorization': getToken()}});
}

// 60. 管理员删除论坛
function adminDeleteForum(adminId, forumId) {
    return axios.post(baseURL + '/admin/deleteForum', {
        adminId: adminId,
        forumId: forumId
    }, {headers: {'Authorization': getToken()}});
}

// 60.5 管理员获取系统日志
function adminGetSystemLog(adminId, lines) {
    return axios.post(baseURL + '/admin/getSystemLog', {
        adminId: adminId,
        lines: lines || 200
    }, {headers: {'Authorization': getToken()}});
}

// 61. AI 智能诊断
function aiDiagnosis(content) {
    return axios.post(baseURL + '/aiDiagnosis', {
        content: content
    }, {headers: {'Authorization': getToken()}});
}

// 62. AI 药物推荐
function drugRecommendation(content) {
    return axios.post(baseURL + '/drugRecommendation', {
        content: content
    }, {headers: {'Authorization': getToken()}});
}
