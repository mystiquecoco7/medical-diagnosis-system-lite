<!-- Copyright (c) 2023~2025 DuYu (202103180009@stu.qlu.edu.cn, https://github.com/duyu09/MMADS-System), Faculty of Computer Science and Technology, Qilu University of Technology (Shandong Academy of Sciences) -->
<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Bell, ChatDotRound, ChatLineSquare, Document, FolderOpened, House, Menu, Plus, Setting, SwitchButton, User, View } from '@element-plus/icons-vue';
import { getCookie, setCookie, getUserAvatar, getUserInfo, logout } from '@/api/api';
import '@/assets/css/clinical-layout.css';

const router = useRouter();
const route = useRoute();
const role = ref(getCookie('role') || '');
const displayName = ref('');
const avatar = ref('');
const collapsed = ref(false);
const drawerOpen = ref(false);
const menuButton = ref(null);
const navigation = ref(null);
const signingOut = ref(false);
const mobileQuery = window.matchMedia('(max-width: 760px)');
const narrow = ref(mobileQuery.matches);
const roleInfo = {
  doctor: {label:'医生', home:'PatientManagement'},
  patient: {label:'患者', home:'PatientChecks'},
  admin: {label:'管理员', home:'AdminPanel'},
  doctor_pending: {label:'资质待审核', home:'AccountSetup'},
};
const groups = [
  {name:'诊疗', items:[
    {name:'PatientManagement', label:'患者管理', icon:User, roles:['doctor']},
    {name:'MedicalRecordOverview', label:'病历管理', icon:FolderOpened, roles:['doctor']},
    {name:'MultimodalDiagnosis', label:'机器辅诊', icon:View, roles:['doctor']},
    {name:'ImportantList', label:'诊疗事项', icon:Bell, roles:['doctor']},
    {name:'PatientChecks', label:'我的检查', icon:Document, roles:['patient']},
    {name:'PatientHistory', label:'历次病历查询', icon:FolderOpened, roles:['patient']},
    {name:'PatientAssistant', label:'AI 小助手', icon:ChatDotRound, roles:['patient']},
  ]},
  {name:'系统管理', items:[
    {name:'AdminPanel', label:'管理面板', icon:Setting, roles:['admin']},
  ]},
  {name:'资源', items:[
    {name:'KnowledgeOverview', label:'知识中心', icon:FolderOpened, roles:['doctor','admin']},
    {name:'Forum', label:'诊疗论坛', icon:ChatLineSquare, roles:['doctor','patient','admin']},
  ]},
  {name:'个人', items:[
    {name:'PersonalPage', label:'我的主页', icon:House},
    {name:'AccountSetup', label:'完善资料', icon:User, roles:['doctor','patient','admin','doctor_pending']},
  ]},
];

const home = computed(() => roleInfo[role.value]?.home || 'PersonalPage');
const roleLabel = computed(() => roleInfo[role.value]?.label || '');
const navGroups = computed(() => groups.map(group => ({
  ...group, items:group.items.filter(item => !item.roles || item.roles.includes(role.value)),
})).filter(group => group.items.length));
const activeName = computed(() => ({
  MedicalRecordInner:role.value === 'patient' ? 'PatientHistory' : 'MedicalRecordOverview',
  ForumInner:'Forum',
}[route.name] || route.name));
const activeGroup = computed(() => navGroups.value.find(group => group.items.some(item => item.name === activeName.value)));
const activeItem = computed(() => activeGroup.value?.items.find(item => item.name === activeName.value));
const detailName = computed(() => ({MedicalRecordInner:'病历详情', ForumInner:'论坛详情'}[route.name]));
const avatarInitial = computed(() => (displayName.value || roleLabel.value || 'M').slice(0,1));
const title = computed(() => activeItem.value?.label || (route.name === 'HomePage' ? '系统首页' : 'MMADS'));

async function refreshIdentity() {
  const userId = getCookie('userId');
  try {
    const {data} = await getUserInfo(userId);
    const user = data?.userInfo;
    if (!user) return;
    role.value = user.role || '';
    displayName.value = user.displayName || user.userName || '';
    setCookie('role', role.value);
    if (user.needsProfile && route.name !== 'AccountSetup') {
      await router.replace({name:'AccountSetup'});
    } else if (route.meta.roles && !route.meta.roles.includes(role.value)) {
      await router.replace({name:home.value});
    }
  } catch {
    // Navigation guards and endpoints handle session expiry and authorization.
  }
  try {
    const {data} = await getUserAvatar(userId);
    avatar.value = data.userAvatar || '';
  } catch { avatar.value = ''; }
}

async function toggleNavigation() {
  if (!narrow.value) {
    collapsed.value = !collapsed.value;
    return;
  }
  if (drawerOpen.value) {
    closeDrawer();
  } else {
    drawerOpen.value = true;
    await nextTick();
    navigation.value?.querySelector('[aria-current="page"], .shell-brand')?.focus();
  }
}

function closeDrawer(returnFocus = true) {
  if (!drawerOpen.value) return;
  drawerOpen.value = false;
  if (returnFocus) nextTick(() => menuButton.value?.focus());
}

function onMediaChange(event) {
  narrow.value = event.matches;
  closeDrawer(false);
}

async function signOut() {
  if (signingOut.value) return;
  signingOut.value = true;
  try { await logout(); }
  catch { /* The session helper clears local credentials even when the server is unavailable. */ }
  finally {
    signingOut.value = false;
    await router.replace({name:'Login'});
  }
}

watch(() => route.fullPath, () => closeDrawer(false));
watch(() => route.name, (name, previous) => {
  if (previous === 'AccountSetup' && name !== 'AccountSetup') refreshIdentity();
});
onMounted(() => {
  mobileQuery.addEventListener('change', onMediaChange);
  refreshIdentity();
});
onUnmounted(() => mobileQuery.removeEventListener('change', onMediaChange));
</script>

<template>
  <div :class="['mmads-shell', {'rail-collapsed':collapsed, 'drawer-open':drawerOpen}]" :data-role="role" @keydown.esc="closeDrawer()">
    <button v-if="drawerOpen" class="drawer-scrim" type="button" aria-label="关闭导航" tabindex="-1" @click="closeDrawer()"></button>
    <aside id="mmads-navigation" ref="navigation" class="shell-rail" :inert="narrow && !drawerOpen">
      <RouterLink :to="{name:home}" class="shell-brand" aria-label="MMADS 诊疗平台" @click="closeDrawer(false)">
        <span class="brand-mark" aria-hidden="true"><el-icon><Plus /></el-icon></span>
        <span class="brand-text"><strong>MMADS</strong><small>多模态辅助诊疗</small></span>
      </RouterLink>
      <nav class="shell-navigation" aria-label="主导航">
        <section v-for="group in navGroups" :key="group.name" class="navigation-section" :aria-label="group.name">
          <p class="navigation-caption" aria-hidden="true">{{ group.name }}</p>
          <RouterLink v-for="item in group.items" :key="item.name" :to="{name:item.name}"
            :class="['navigation-link', {current:item.name === activeName}]" :title="collapsed && !narrow ? item.label : undefined"
            :aria-label="item.label" :aria-current="item.name === activeName ? 'page' : undefined" @click="closeDrawer(false)">
            <el-icon><component :is="item.icon" /></el-icon><span>{{ item.label }}</span>
          </RouterLink>
        </section>
      </nav>
    </aside>

    <div class="shell-main" :inert="narrow && drawerOpen">
      <header class="shell-topbar">
        <button ref="menuButton" type="button" class="topbar-icon menu-toggle" aria-controls="mmads-navigation"
          :aria-label="narrow ? '打开导航' : collapsed ? '展开侧栏' : '收起侧栏'"
          :aria-expanded="narrow ? drawerOpen : !collapsed" @click="toggleNavigation">
          <el-icon><Menu /></el-icon>
        </button>
        <nav aria-label="当前位置" class="shell-crumb">
          <span v-if="activeGroup" class="crumb-prefix">{{ activeGroup.name }}</span>
          <span v-if="activeGroup" class="crumb-divider" aria-hidden="true">/</span>
          <RouterLink v-if="detailName && activeItem" :to="{name:activeItem.name}">{{ title }}</RouterLink>
          <strong v-else>{{ title }}</strong>
          <template v-if="detailName"><span class="crumb-divider" aria-hidden="true">/</span><strong>{{ detailName }}</strong></template>
        </nav>
        <div class="shell-account">
          <RouterLink :to="{name:'PersonalPage'}" class="account-profile" aria-label="打开个人主页">
            <el-avatar :src="avatar || undefined" :size="32">{{ avatarInitial }}</el-avatar>
            <span class="account-name">{{ displayName }}</span>
            <span v-if="roleLabel" class="account-role">{{ roleLabel }}</span>
          </RouterLink>
          <button type="button" class="topbar-icon logout-action" :disabled="signingOut" aria-label="退出登录" title="退出登录" @click="signOut">
            <el-icon><SwitchButton /></el-icon><span>退出</span>
          </button>
        </div>
      </header>
      <div id="mmads-content" class="shell-content">
        <RouterView />
      </div>
    </div>
  </div>
</template>

<style scoped>
.mmads-shell { display:grid; grid-template-columns:224px minmax(0,1fr); height:100dvh; overflow:hidden; }
.mmads-shell.rail-collapsed { grid-template-columns:68px minmax(0,1fr); }
.shell-rail { box-sizing:border-box; display:flex; flex-direction:column; min-height:0; background:var(--mm-rail); color:var(--mm-ink); border-right:1px solid var(--mm-border); }
.shell-brand { flex:none; height:74px; display:flex; align-items:center; gap:11px; margin:0 15px; padding:0 8px; border-bottom:1px solid var(--mm-border); color:inherit; text-decoration:none; }
.brand-mark { display:grid; flex:none; place-items:center; width:36px; height:36px; border-radius:11px; color:#fff; background:var(--mm-accent); box-shadow:0 0 0 3px var(--mm-selected); }
.brand-mark .el-icon { font-size:23px; font-weight:900; }
.brand-text { display:grid; gap:2px; white-space:nowrap; }
.brand-text strong { font-size:19px; line-height:1.15; letter-spacing:.065em; }
.brand-text small { color:var(--mm-muted); font-size:13px; }
.shell-navigation { min-height:0; overflow:auto; scrollbar-width:thin; padding:12px 12px 20px; }
.navigation-section + .navigation-section { margin-top:17px; }
.navigation-caption { color:var(--mm-muted); font-size:var(--mm-meta); line-height:22px; padding:0 9px; margin:0 0 4px; }
.navigation-link { position:relative; display:flex; align-items:center; gap:11px; min-height:44px; padding:3px 10px; box-sizing:border-box; border-radius:7px; color:var(--mm-ink); text-decoration:none; font-size:var(--mm-body); line-height:1.3; }
.navigation-link + .navigation-link { margin-top:3px; }
.navigation-link .el-icon { font-size:18px; flex:none; }
.navigation-link:hover { background:var(--mm-accent-light); color:var(--mm-accent); }
.navigation-link.current { background:var(--mm-selected); color:var(--mm-accent); font-weight:650; }
.navigation-link.current::after { content:''; position:absolute; right:8px; top:50%; width:5px; height:5px; border-radius:50%; background:var(--mm-accent); transform:translateY(-50%); }
.shell-main { display:grid; grid-template-rows:auto minmax(0,1fr); min-width:0; min-height:0; }
.shell-topbar { position:relative; z-index:5; background:#fff; border-bottom:1px solid var(--mm-border); min-height:64px; display:flex; align-items:center; gap:12px; padding:0 clamp(10px,2vw,24px); }
.topbar-icon { flex:none; display:inline-flex; gap:7px; height:40px; min-width:40px; align-items:center; justify-content:center; padding:0 8px; border:0; border-radius:7px; background:transparent; font:inherit; font-size:var(--mm-meta); color:var(--mm-muted); cursor:pointer; }
.topbar-icon .el-icon { font-size:18px; }
.topbar-icon:hover,.account-profile:hover { background:var(--mm-accent-light); color:var(--mm-accent); }
.topbar-icon:disabled { cursor:wait; }
.shell-crumb { display:flex; align-items:center; gap:9px; min-width:0; white-space:nowrap; font-size:var(--mm-body); }
.shell-crumb strong { font-weight:650; overflow:hidden; text-overflow:ellipsis; }
.shell-crumb a { color:var(--mm-accent); text-decoration:none; }
.crumb-prefix,.crumb-divider { color:var(--mm-muted); }
.shell-account { display:flex; gap:8px; margin-left:auto; align-items:center; min-width:0; }
.account-profile { display:flex; align-items:center; gap:8px; color:var(--mm-ink); text-decoration:none; padding:4px 7px; border-radius:8px; min-width:0; }
.account-profile .el-avatar { color:var(--mm-accent); background:var(--mm-avatar); flex:none; }
.account-name { font-size:var(--mm-meta); max-width:150px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.account-role { color:var(--mm-accent); background:var(--mm-accent-light); padding:4px 7px; border-radius:6px; font-size:var(--mm-meta); white-space:nowrap; }
.logout-action { margin-left:2px; }
.shell-content { min-width:0; min-height:0; display:flex; align-items:stretch; overflow:auto; }
.shell-content > :deep(*) { min-width:0; }
.rail-collapsed .shell-brand { padding:0; justify-content:center; margin:0 7px; }
.rail-collapsed .brand-text,.rail-collapsed .navigation-caption,.rail-collapsed .navigation-link span { display:none; }
.rail-collapsed .shell-navigation { padding-inline:8px; }
.rail-collapsed .navigation-link { justify-content:center; }
.rail-collapsed .navigation-link.current::after { right:4px; }
.drawer-scrim { display:none; }
@media (max-width:760px) {
  .mmads-shell,.mmads-shell.rail-collapsed { grid-template-columns:minmax(0,1fr); }
  .shell-rail { position:fixed; inset:0 auto 0 0; z-index:12; width:min(245px,82vw); visibility:hidden; transform:translateX(-100%); transition:transform .18s ease,visibility .18s; }
  .drawer-open .shell-rail { visibility:visible; transform:translateX(0); }
  .drawer-open .drawer-scrim { display:block; position:fixed; inset:0; z-index:11; border:0; background:#0a132768; }
  .rail-collapsed .brand-text { display:grid; }
  .rail-collapsed .navigation-caption,.rail-collapsed .navigation-link span { display:block; }
  .rail-collapsed .shell-brand { padding:0 8px; justify-content:flex-start; margin:0 15px; }
  .rail-collapsed .shell-navigation { padding-inline:12px; }
  .rail-collapsed .navigation-link { justify-content:flex-start; }
  .shell-topbar { min-height:52px; gap:5px; }
  .crumb-prefix,.crumb-prefix + .crumb-divider,.account-name,.logout-action span { display:none; }
  .shell-account { gap:2px; }
  .account-profile { gap:4px; padding:3px; }
}
@media (max-width:360px) { .account-role { display:none; } }
@media (prefers-reduced-motion:reduce) { .shell-rail { transition:none; } }
</style>
