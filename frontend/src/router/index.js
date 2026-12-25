// 该文件为“智能多模态辅助诊疗系统”前端路由配置文件。
import { createRouter, createWebHistory } from 'vue-router';

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'root',
      redirect:'/Login'
    },
    {
      path: '/main',
      name: 'main',
      redirect: '/main/HomePage',
      component: () => import('@/components/MainView.vue'),
      children:[
        {
          path: 'AccountSetup',
          name: 'AccountSetup',
          component: () => import('@/components/modules/AccountSetup.vue'),
          meta: { title: '完善个人资料 - MMADS', roles: ['patient', 'doctor', 'doctor_pending', 'admin'] }
        },
        {
          path: 'ClinicalWorkspace',
          redirect: () => ({ name: sessionStorage.getItem('role') === 'patient' ? 'PatientChecks' : 'PatientManagement' })
        },
        {
          path: 'PatientManagement',
          name: 'PatientManagement',
          component: () => import('@/components/modules/PatientManagement.vue'),
          meta: { title: '患者管理 - MMADS', roles: ['doctor'] }
        },
        {
          path: 'PatientChecks',
          name: 'PatientChecks',
          component: () => import('@/components/modules/PatientChecks.vue'),
          meta: { title: '我的检查 - MMADS', roles: ['patient'] }
        },
        {
          path: 'PatientHistory',
          name: 'PatientHistory',
          component: () => import('@/components/modules/PatientHistory.vue'),
          meta: { title: '历次病历查询 - MMADS', roles: ['patient'] }
        },
        {
          path: 'PatientAssistant',
          name: 'PatientAssistant',
          component: () => import('@/components/modules/PatientAssistant.vue'),
          meta: { title: '患者 AI 助手 - MMADS', roles: ['patient'] }
        },
        {
          path: 'MultimodalDiagnosis',
          name: 'MultimodalDiagnosis',
          component: () => import('@/components/modules/MultimodalDiagnosis.vue'),
          meta: {
            title: '智能多模态诊断 - 智能多模态辅助诊疗系统',
            roles: ['doctor']
          }
        },
        {
          path: 'PersonalPage',
          name: 'PersonalPage',
          meta: {
            title: '用户信息 - 智能多模态辅助诊疗系统'
          },
          component: () => import('@/components/modules/PersonalPage.vue'),
        },
        {
          path: 'PsyChat',
          redirect: { name: 'MultimodalDiagnosis' },
        },
        {
          path: 'PsyChatDM',
          redirect: { name: 'MultimodalDiagnosis' },
        },
        {
          path: 'Forum',
          name: 'Forum',
          meta: {
            title: '专属医学与诊疗论坛平台 - 智能多模态辅助诊疗系统',
            roles: ['doctor', 'patient', 'admin']
          },
          component: () => import('@/components/modules/Forum.vue'),
        },
        {
          path: 'MedicalRecordOverview',
          name: 'MedicalRecordOverview',
          meta: {
            title: '病历概览 - 智能多模态辅助诊疗系统',
            roles: ['doctor']
          },
          component: () => import('@/components/modules/MedicalRecordOverview.vue'),
        },
        {
          path: 'MedicalRecordInner',
          name: 'MedicalRecordInner',
          meta: {
            title: '病历详情 - 智能多模态辅助诊疗系统',
            roles: ['doctor', 'patient']
          },
          component: () => import('@/components/modules/MedicalRecordInner.vue'),
        },
        {
          path: 'ForumInner',
          name: 'ForumInner',
          meta: {
            title: '专属医学与诊疗论坛平台 - 智能多模态辅助诊疗系统',
            roles: ['doctor', 'patient', 'admin']
          },
          component: () => import('@/components/modules/ForumInner.vue'),
        },
        {
          path: 'ImportantList',
          name: 'ImportantList',
          meta: {
            title: '重要事项清单 - 智能多模态辅助诊疗系统'
          },
          component: () => import('@/components/modules/ImportantList.vue'),
        },
        {
          path: 'KnowledgeOverview',
          name: 'KnowledgeOverview',
          meta: {
            title: '知识库管理 - 智能多模态辅助诊疗系统'
          },
          component: () => import('@/components/modules/KnowledgeOverview.vue'),
        },
        {
          path: 'HomePage',
          name: 'HomePage',
          meta: {
            title: '欢迎使用智能多模态辅助诊疗系统'
          },
          component: () => import('@/components/modules/HomePage.vue'),
        },
        {
          path: 'AdminPanel',
          name: 'AdminPanel',
          meta: {
            title: '管理员控制面板 - 智能多模态辅助诊疗系统'
          },
          component: () => import('@/components/modules/AdminPanel.vue'),
        },
      ]
    },
    {
      path:'/Login',
      name:'Login',
      meta: {
        title: '用户登录 - 智能多模态辅助诊疗系统'
      },
      component: () => import('@/components/modules/Login.vue'),
    },
    {
      path:'/LoginMobile',
      name:'LoginMobile',
      meta: {
        title: '用户登录 - 智能多模态辅助诊疗系统'
      },
      component: () => import('@/components/modules/LoginMobile.vue'),
    },
    {
      path:'/Register',
      name:'Register',
      meta: {
        title: '用户注册 - 智能多模态辅助诊疗系统'
      },
      component: () => import('@/components/modules/Register.vue'),
    },
    {
      path:'/:catchAll(.*)',
      name:'NotFound',
      meta: {
        title: '404 - 智能多模态辅助诊疗系统'
      },
      component: ()=>import('@/components/modules/NotFound.vue'),
    }
  ]
});

router.beforeEach((to, from, next) => {
  if (to.matched.some(record => record.name === 'main') && !sessionStorage.getItem('token')) {
    return next({ name: 'Login' });
  }
  if (to.name === 'AdminPanel' && sessionStorage.getItem('role') !== 'admin') {
    return next({ name: 'HomePage' });
  }
  const role = sessionStorage.getItem('role');
  if (to.meta.roles && !to.meta.roles.includes(role)) {
    const destination = to.name === 'MedicalRecordOverview' && role === 'patient' ? 'PatientHistory'
      : ({admin:'AdminPanel', patient:'PatientChecks', doctor:'PatientManagement'}[role] || 'PersonalPage');
    return next({ name: destination });
  }
  if (to.meta.title) {
    document.title = to.meta.title
  }
  next();
});

export default router;
