<!-- 管理员审核面板 -->
<script>
import { getCookie, adminGetUsers, adminBanUser, adminGetPendingPosts, clinicalPost, clinicalGet,
  adminApprovePost, adminRejectPost, adminDeletePostPermanently, adminGetAllPosts,
  adminGetPendingProfileChanges, adminApproveProfileChange, adminRejectProfileChange,
  adminGetAllForums, adminDeleteForum, adminGetSystemLog,
  getUserAvatar } from "@/api/api";
import { errHandle, msgHandle, successHandle, convertTimeChinese } from "@/utils/tools";
import { Search, Refresh, UserFilled, WarningFilled } from "@element-plus/icons-vue";

export default {
  name: "AdminPanel",
  components: { Search, Refresh, UserFilled, WarningFilled },
  data() {
    return {
      adminId: getCookie("userId") || "",
      activeTab: "users",
      // 用户管理
      userList: [],
      userSearchKeyword: "",
      userLoading: false,
      // 论坛帖子审核
      pendingPosts: [],
      allPosts: [],
      postLoading: false,
      postTabActive: "pending",
      // 论坛管理
      allForums: [],
      forumLoading: false,
      // 个人信息修改审核
      pendingProfileChanges: [],
      profileLoading: false,
      // 系统日志
      logContent: "",
      logInfo: null,       // { totalLines, shownLines, fileSizeMB, lastModified, logFile }
      logLoading: false,
      logLines: 200,       // 默认显示 200 行
      logAutoRefresh: false,
      logRefreshTimer: null,
    };
  },
  mounted() {
    this.loadUsers();
  },
  beforeUnmount() {
    if (this.logRefreshTimer) {
      clearInterval(this.logRefreshTimer);
      this.logRefreshTimer = null;
    }
  },
  methods: {
    // ===== 用户管理 =====
    async loadUsers() {
      this.userLoading = true;
      try {
        const res = await adminGetUsers(this.adminId, this.userSearchKeyword);
        if (res.data.code === 0) {
          this.userList = res.data.userList;
        } else {
          errHandle(res.data.msg);
          if (res.data.msg.includes('无管理员权限')) {
            this.$router.push('/main/HomePage');
          }
        }
      } catch (e) {
        errHandle("加载用户列表失败");
      }
      this.userLoading = false;
    },
    async banUser(userId, userName, action) {
      const actionText = action === "ban" ? "封禁" : "解封";
      try {
        const res = await adminBanUser(this.adminId, userId, action);
        if (res.data.code === 0) {
          successHandle(`用户 "${userName}" 已${actionText}`);
          this.loadUsers();
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle(`${actionText}失败`);
      }
    },
    async approveDoctor(user) {
      let profile;
      try {
        const response = await clinicalGet('admin/doctor-profile/' + encodeURIComponent(user.userId));
        profile = response.data.data;
      } catch (error) { errHandle(error.response?.data?.detail || '无法读取医生资料'); return; }
      try {
        await this.$confirm(`姓名：${profile.full_name}\n医院：${profile.hospital}\n科室：${profile.department}\n职称：${profile.professional_title}\n执业证书编号：${profile.license_number}\n请核验实际资质后确认。`, '开通医师权限', {customClass: 'doctor-approval-dialog', confirmButtonText: '确认已核验'});
      } catch { return; }
      try {
        await clinicalPost('admin/approve-doctor', {userId: user.userId, verified: true, profileUpdatedAt: profile.updated_at});
        successHandle('医生权限已批准，账号重新登录后可使用');
        this.loadUsers();
      } catch (error) {
        errHandle(error.response?.data?.detail || '批准失败');
      }
    },
    searchUsers() {
      this.loadUsers();
    },
    // ===== 帖子审核 =====
    async loadPendingPosts() {
      this.postLoading = true;
      try {
        const res = await adminGetPendingPosts(this.adminId);
        if (res.data.code === 0) {
          this.pendingPosts = res.data.pendingPosts;
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("加载待审核帖子失败");
      }
      this.postLoading = false;
    },
    async loadAllPosts() {
      this.postLoading = true;
      try {
        const res = await adminGetAllPosts(this.adminId);
        if (res.data.code === 0) {
          this.allPosts = res.data.allPosts;
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("加载所有帖子失败");
      }
      this.postLoading = false;
    },
    async approvePost(postId) {
      try {
        const res = await adminApprovePost(this.adminId, postId);
        if (res.data.code === 0) {
          successHandle("帖子已审核通过");
          this.loadPendingPosts();
          this.loadAllPosts();
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("操作失败");
      }
    },
    async rejectPost(postId) {
      try {
        const res = await adminRejectPost(this.adminId, postId);
        if (res.data.code === 0) {
          successHandle("帖子已拒绝");
          this.loadPendingPosts();
          this.loadAllPosts();
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("操作失败");
      }
    },
    async deletePostPermanently(postId) {
      try {
        const res = await adminDeletePostPermanently(this.adminId, postId);
        if (res.data.code === 0) {
          successHandle("帖子已永久删除");
          this.loadPendingPosts();
          this.loadAllPosts();
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("操作失败");
      }
    },
    onPostTabChange() {
      if (this.postTabActive === "pending") {
        this.loadPendingPosts();
      } else {
        this.loadAllPosts();
      }
    },
    // ===== 个人信息修改审核 =====
    async loadPendingProfileChanges() {
      this.profileLoading = true;
      try {
        const res = await adminGetPendingProfileChanges(this.adminId);
        if (res.data.code === 0) {
          this.pendingProfileChanges = res.data.pendingChanges;
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("加载待审核信息修改失败");
      }
      this.profileLoading = false;
    },
    async approveProfileChange(requestId) {
      try {
        const res = await adminApproveProfileChange(this.adminId, requestId);
        if (res.data.code === 0) {
          successHandle("信息修改已审核通过");
          this.loadPendingProfileChanges();
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("操作失败");
      }
    },
    async rejectProfileChange(requestId) {
      try {
        const res = await adminRejectProfileChange(this.adminId, requestId);
        if (res.data.code === 0) {
          successHandle("信息修改已拒绝");
          this.loadPendingProfileChanges();
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("操作失败");
      }
    },
    onTabChange(tabName) {
      if (tabName === "users") this.loadUsers();
      else if (tabName === "posts") this.onPostTabChange();
      else if (tabName === "forums") this.loadAllForums();
      else if (tabName === "profile") this.loadPendingProfileChanges();
      else if (tabName === "logs") this.loadSystemLog();
    },
    // ===== 论坛管理 =====
    async loadAllForums() {
      this.forumLoading = true;
      try {
        const res = await adminGetAllForums(this.adminId);
        if (res.data.code === 0) {
          this.allForums = res.data.allForums;
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("加载论坛列表失败");
      }
      this.forumLoading = false;
    },
    async deleteForumById(forumId, forumName) {
      try {
        const res = await adminDeleteForum(this.adminId, forumId);
        if (res.data.code === 0) {
          successHandle(`论坛 "${forumName}" 已删除`);
          this.loadAllForums();
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("删除论坛失败");
      }
    },
    getForumTypeText(type) {
      if (type == 0) return "医学知识论坛";
      if (type == 1) return "病情讨论区";
      return "其他";
    },
    getForumPermissionText(perm) {
      if (perm == 0) return "不限人员";
      if (perm == 1) return "仅医师";
      if (perm == 2) return "仅患者";
      return "未知";
    },
    formatTime(ts) {
      if (!ts) return "未知";
      return convertTimeChinese(ts * 1000);
    },
    getStatusText(status) {
      if (status === 0) return "正常";
      if (status === 1) return "已封禁";
      return "未知";
    },
    getReviewStatusText(status) {
      if (status === "approved") return "已通过";
      if (status === "pending") return "待审核";
      if (status === "rejected") return "已拒绝";
      return "未知";
    },
    getReviewStatusColor(status) {
      if (status === "approved") return "success";
      if (status === "pending") return "warning";
      if (status === "rejected") return "danger";
      return "info";
    },
    // ===== 系统日志 =====
    async loadSystemLog() {
      this.logLoading = true;
      try {
        const res = await adminGetSystemLog(this.adminId, this.logLines);
        if (res.data.code === 0) {
          this.logContent = res.data.logContent;
          this.logInfo = {
            totalLines: res.data.totalLines,
            shownLines: res.data.shownLines,
            fileSizeMB: res.data.fileSizeMB,
            lastModified: res.data.lastModified,
            logFile: res.data.logFile
          };
        } else {
          errHandle(res.data.msg);
        }
      } catch (e) {
        errHandle("加载系统日志失败");
      }
      this.logLoading = false;
    },
    toggleAutoRefresh() {
      if (this.logAutoRefresh) {
        // 启动自动刷新（每 10 秒）
        this.logRefreshTimer = setInterval(() => {
          this.loadSystemLog();
        }, 10000);
      } else {
        // 停止自动刷新
        if (this.logRefreshTimer) {
          clearInterval(this.logRefreshTimer);
          this.logRefreshTimer = null;
        }
      }
    },
    scrollToBottom() {
      const el = this.$refs.logContentArea;
      if (el) {
        el.scrollTop = el.scrollHeight;
      }
    },
    scrollToTop() {
      const el = this.$refs.logContentArea;
      if (el) {
        el.scrollTop = 0;
      }
    },
    getLogLevelColor(line) {
      if (line.includes('[ERROR]') || line.includes('ERROR ')) return 'color: #f56c6c;';
      if (line.includes('[WARNING]') || line.includes('WARNING ')) return 'color: #e6a23c;';
      if (line.includes('[INFO]') || line.includes('INFO ')) return 'color: #409eff;';
      if (line.includes('[DEBUG]') || line.includes('DEBUG ')) return 'color: #909399;';
      return '';
    },
  },
};
</script>

<template>
  <div id="AdminPanel-MainDiv">
    <el-header id="AdminPanel-elHeader">
      <div id="AdminPanel-elHeader-title">
        <el-icon :size="28"><WarningFilled /></el-icon>
        &nbsp;管理员控制面板
      </div>
    </el-header>

    <div id="AdminPanel-Div01">
      <el-tabs v-model="activeTab" id="AdminPanel-elTab" @tab-change="onTabChange">
        <!-- ===== 用户管理 Tab ===== -->
        <el-tab-pane label="用户管理" name="users">
          <div style="display: flex; align-items: center; margin-bottom: 1rem;">
            <el-input
              v-model="userSearchKeyword"
              placeholder="搜索用户名/联系方式/科室"
              :prefix-icon="Search"
              style="width: 300px; margin-right: 0.5rem;"
              @keyup.enter="searchUsers"
            />
            <el-button type="primary" @click="searchUsers">搜索</el-button>
            <el-button :icon="Refresh" @click="loadUsers" style="margin-left:0.5rem;">刷新</el-button>
          </div>

          <div v-loading="userLoading" element-loading-text="加载用户列表...">
            <el-table :data="userList" border stripe style="width: 100%;" max-height="55vh">
              <el-table-column prop="userId" label="用户ID" width="120" />
              <el-table-column prop="userName" label="登录账号" width="115" />
              <el-table-column prop="displayName" label="个人姓名" width="115" />
              <el-table-column prop="role" label="角色" width="115">
                <template #default="scope">
                  <el-tag v-if="scope.row.role === 'doctor'" type="success">医生</el-tag>
                  <el-tag v-else-if="scope.row.role === 'doctor_pending'" type="warning">医生待审核</el-tag>
                  <el-tag v-else-if="scope.row.role === 'patient'">患者</el-tag>
                  <el-tag v-else>用户</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="userSex" label="性别" width="60" />
              <el-table-column prop="userAge" label="年龄" width="60" />
              <el-table-column prop="userFrom" label="机构 / 地区" width="120" />
              <el-table-column prop="userContact" label="联系方式" width="130" />
              <el-table-column prop="department" label="科室" width="100" />
              <el-table-column label="状态" width="90">
                <template #default="scope">
                  <el-tag :type="scope.row.status === 0 ? 'success' : 'danger'">
                    {{ getStatusText(scope.row.status) }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="205" fixed="right">
                <template #default="scope">
                  <el-button v-if="scope.row.role === 'doctor_pending' && scope.row.status === 0" size="small" type="primary" @click="approveDoctor(scope.row)">查看资质并审核</el-button>
                  <el-button
                    v-if="scope.row.status === 0"
                    type="danger"
                    size="small"
                    @click="banUser(scope.row.userId, scope.row.userName, 'ban')"
                  >
                    封禁
                  </el-button>
                  <el-button
                    v-else
                    type="success"
                    size="small"
                    @click="banUser(scope.row.userId, scope.row.userName, 'unban')"
                  >
                    解封
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </el-tab-pane>

        <!-- ===== 论坛帖子审核 Tab ===== -->
        <el-tab-pane label="论坛审核" name="posts">
          <div style="margin-bottom: 1rem;">
            <el-radio-group v-model="postTabActive" @change="onPostTabChange">
              <el-radio-button label="pending">待审核帖子</el-radio-button>
              <el-radio-button label="all">全部帖子</el-radio-button>
            </el-radio-group>
            <el-button :icon="Refresh" @click="onPostTabChange" style="margin-left:1rem;">刷新</el-button>
          </div>

          <!-- 待审核帖子 -->
          <div v-if="postTabActive === 'pending'" v-loading="postLoading">
            <div v-if="pendingPosts.length === 0" style="text-align:center;color:#999;padding:2rem;">
              暂无待审核帖子
            </div>
            <div v-for="post in pendingPosts" :key="post.postId" class="AdminPanel-PostItem">
              <div class="AdminPanel-PostHeader">
                <span><b>帖子ID:</b> {{ post.postId }}</span>
                <span><b>论坛:</b> {{ post.forumName }}</span>
                <span><b>发布者:</b> {{ post.posterName }} ({{ post.postPosterId }})</span>
                <span><b>时间:</b> {{ formatTime(post.postCreateTime) }}</span>
              </div>
              <div class="AdminPanel-PostContent">{{ post.postContent }}</div>
              <div v-if="post.postImages && post.postImages.length > 0" class="AdminPanel-PostImages">
                <el-image
                  v-for="(img, idx) in post.postImages"
                  :key="idx"
                  :src="img"
                  style="width:60px;height:60px;border-radius:4px;margin-right:0.5rem;"
                  :preview-src-list="post.postImages"
                  :initial-index="idx"
                  fit="cover"
                />
              </div>
              <div class="AdminPanel-PostActions">
                <el-button type="success" size="small" @click="approvePost(post.postId)">审核通过</el-button>
                <el-button type="danger" size="small" @click="rejectPost(post.postId)">拒绝</el-button>
                <el-popconfirm title="确定永久删除此帖子？" @confirm="deletePostPermanently(post.postId)">
                  <template #reference>
                    <el-button type="danger" size="small" plain>永久删除</el-button>
                  </template>
                </el-popconfirm>
              </div>
            </div>
          </div>

          <!-- 全部帖子 -->
          <div v-if="postTabActive === 'all'" v-loading="postLoading">
            <el-table :data="allPosts" border stripe style="width:100%;" max-height="55vh">
              <el-table-column prop="postId" label="帖子ID" width="80" />
              <el-table-column prop="forumName" label="所属论坛" width="120" />
              <el-table-column prop="posterName" label="发布者" width="100" />
              <el-table-column prop="postContent" label="内容" min-width="200">
                <template #default="scope">
                  {{ scope.row.postContent ? scope.row.postContent.substring(0, 60) + '...' : '' }}
                </template>
              </el-table-column>
              <el-table-column prop="postPraiseNumber" label="点赞数" width="80" />
              <el-table-column label="审核状态" width="100">
                <template #default="scope">
                  <el-tag :type="getReviewStatusColor(scope.row.reviewStatus)">
                    {{ getReviewStatusText(scope.row.reviewStatus) }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="150">
                <template #default="scope">
                  <el-button
                    v-if="scope.row.reviewStatus === 'pending'"
                    type="success" size="small"
                    @click="approvePost(scope.row.postId)"
                  >通过</el-button>
                  <el-button
                    v-if="scope.row.reviewStatus === 'pending'"
                    type="danger" size="small"
                    @click="rejectPost(scope.row.postId)"
                  >拒绝</el-button>
                  <el-popconfirm title="确定永久删除？" @confirm="deletePostPermanently(scope.row.postId)">
                    <template #reference>
                      <el-button type="danger" size="small" plain>删除</el-button>
                    </template>
                  </el-popconfirm>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </el-tab-pane>

        <!-- ===== 论坛管理 Tab ===== -->
        <el-tab-pane label="论坛管理" name="forums">
          <div style="margin-bottom: 1rem;">
            <el-button :icon="Refresh" @click="loadAllForums">刷新</el-button>
          </div>

          <div v-loading="forumLoading">
            <div v-if="allForums.length === 0 && !forumLoading" style="text-align:center;color:#999;padding:2rem;">
              暂无论坛数据
            </div>
            <el-table :data="allForums" border stripe style="width:100%;" max-height="55vh">
              <el-table-column prop="forumId" label="论坛ID" width="80" />
              <el-table-column prop="forumName" label="论坛名称" min-width="180" />
              <el-table-column label="论坛类型" width="130">
                <template #default="scope">
                  {{ getForumTypeText(scope.row.forumType) }}
                </template>
              </el-table-column>
              <el-table-column label="权限" width="100">
                <template #default="scope">
                  {{ getForumPermissionText(scope.row.forumPermission) }}
                </template>
              </el-table-column>
              <el-table-column prop="forumCreatorName" label="创建者" width="120" />
              <el-table-column label="创建时间" width="170">
                <template #default="scope">
                  {{ formatTime(scope.row.forumCreateTime) }}
                </template>
              </el-table-column>
              <el-table-column label="操作" width="120" fixed="right">
                <template #default="scope">
                  <el-popconfirm
                    :title="`确定删除论坛「${scope.row.forumName}」？此操作将同时删除该论坛下所有帖子，不可恢复！`"
                    @confirm="deleteForumById(scope.row.forumId, scope.row.forumName)"
                  >
                    <template #reference>
                      <el-button type="danger" size="small" plain>删除</el-button>
                    </template>
                  </el-popconfirm>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </el-tab-pane>

        <!-- ===== 个人信息修改审核 Tab ===== -->
        <el-tab-pane label="信息修改审核" name="profile">
          <div style="margin-bottom: 1rem;">
            <el-button :icon="Refresh" @click="loadPendingProfileChanges">刷新</el-button>
          </div>

          <div v-loading="profileLoading">
            <div v-if="pendingProfileChanges.length === 0" style="text-align:center;color:#999;padding:2rem;">
              暂无待审核的个人信息修改
            </div>
            <div v-for="req in pendingProfileChanges" :key="req.requestId" class="AdminPanel-ProfileItem">
              <div class="AdminPanel-ProfileHeader">
                <span><b>请求ID:</b> {{ req.requestId }}</span>
                <span><b>用户:</b> {{ req.userName }} ({{ req.userId }})</span>
                <span><b>提交时间:</b> {{ formatTime(req.createdAt) }}</span>
              </div>
              <div class="AdminPanel-ProfileData">
                <el-descriptions :column="2" border size="small">
                  <el-descriptions-item v-if="req.requestData.userName" label="姓名">
                    {{ req.requestData.userName }}
                  </el-descriptions-item>
                  <el-descriptions-item v-if="req.requestData.userSex !== undefined" label="性别">
                    {{ req.requestData.userSex == 0 ? '男' : '女' }}
                  </el-descriptions-item>
                  <el-descriptions-item v-if="req.requestData.userAge" label="年龄">
                    {{ req.requestData.userAge }}
                  </el-descriptions-item>
                  <el-descriptions-item v-if="req.requestData.userType !== undefined" label="用户类型">
                    {{ req.requestData.userType == 0 ? '患者' : req.requestData.userType == 1 ? '医师' : '其他人员' }}
                  </el-descriptions-item>
                  <el-descriptions-item v-if="req.requestData.userFrom" label="来源">
                    {{ req.requestData.userFrom }}
                  </el-descriptions-item>
                  <el-descriptions-item v-if="req.requestData.userContact" label="联系方式">
                    {{ req.requestData.userContact }}
                  </el-descriptions-item>
                  <el-descriptions-item v-if="req.requestData.department" label="科室">
                    {{ req.requestData.department }}
                  </el-descriptions-item>
                  <el-descriptions-item v-if="req.requestData.userDescription" label="用户描述" :span="2">
                    {{ req.requestData.userDescription }}
                  </el-descriptions-item>
                  <el-descriptions-item v-if="req.requestData.userImportantInfo" label="重要信息" :span="2">
                    {{ req.requestData.userImportantInfo }}
                  </el-descriptions-item>
                </el-descriptions>
              </div>
              <div class="AdminPanel-ProfileActions">
                <el-button type="success" @click="approveProfileChange(req.requestId)">审核通过</el-button>
                <el-button type="danger" @click="rejectProfileChange(req.requestId)">拒绝</el-button>
              </div>
            </div>
          </div>
        </el-tab-pane>

        <!-- ===== 系统日志 Tab ===== -->
        <el-tab-pane label="系统日志" name="logs">
          <!-- 工具栏 -->
          <div style="display: flex; align-items: center; gap: 0.75rem; margin-bottom: 1rem; flex-wrap: wrap;">
            <span style="font-size: 0.9rem; color: #606266;">显示行数:</span>
            <el-select v-model="logLines" size="small" style="width: 110px;" @change="loadSystemLog">
              <el-option :value="50" label="50 行" />
              <el-option :value="100" label="100 行" />
              <el-option :value="200" label="200 行" />
              <el-option :value="500" label="500 行" />
              <el-option :value="1000" label="1000 行" />
              <el-option :value="2000" label="2000 行" />
            </el-select>
            <el-button :icon="Refresh" size="small" @click="loadSystemLog">刷新日志</el-button>
            <el-switch
              v-model="logAutoRefresh"
              active-text="自动刷新"
              inactive-text=""
              size="small"
              @change="toggleAutoRefresh"
            />
            <el-button size="small" @click="scrollToTop">↑ 顶部</el-button>
            <el-button size="small" @click="scrollToBottom">↓ 底部</el-button>
          </div>

          <!-- 日志信息 -->
          <div v-if="logInfo" style="display: flex; gap: 2rem; font-size: 0.85rem; color: #909399; margin-bottom: 0.5rem; flex-wrap: wrap;">
            <span>📄 {{ logInfo.logFile }}</span>
            <span>📏 共 {{ logInfo.totalLines }} 行 | 显示 {{ logInfo.shownLines }} 行</span>
            <span>💾 {{ logInfo.fileSizeMB }} MB</span>
            <span>🕒 最后更新: {{ logInfo.lastModified }}</span>
          </div>

          <!-- 日志内容 -->
          <div
            ref="logContentArea"
            v-loading="logLoading"
            element-loading-text="加载系统日志..."
            class="AdminPanel-LogArea"
            style="background: #1e1e1e; color: #d4d4d4; padding: 1rem; border-radius: 8px;
                   font-family: 'Consolas', 'Courier New', monospace; font-size: 0.82rem;
                   white-space: pre-wrap; word-break: break-all; overflow: auto; max-height: 55vh;
                   line-height: 1.6;"
          >
            <template v-if="logContent">
              <div
                v-for="(line, idx) in logContent.split('\n')"
                :key="idx"
                :style="getLogLevelColor(line)"
              >{{ line }}</div>
            </template>
            <div v-else style="text-align:center; color:#999; padding:2rem;">
              暂无日志内容
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<style scoped>
@font-face {
  font-family: HPHS;
  src: url("/fonts/HPHS.woff");
}
#AdminPanel-MainDiv {
  width: 100%;
  background-color: white;
  overflow: auto;
}
#AdminPanel-elHeader {
  height: 3.75rem;
  color: white;
  background-image: linear-gradient(to right, rgb(220, 30, 30), darkred);
  box-shadow: 0 0.35rem 0.35rem 0 rgba(0,0,0,0.5);
  border-radius: 0 0 10px 10px;
  display: flex;
  align-items: center;
}
#AdminPanel-elHeader-title {
  font-family: HPHS, serif;
  font-size: 1.75rem;
  display: flex;
  align-items: center;
  text-shadow: 2px 2px black;
}
#AdminPanel-Div01 {
  padding: 1.5rem;
}
#AdminPanel-elTab {
  font-family: HPHS, serif;
}
.AdminPanel-PostItem {
  border: 1px solid #e0e0e0;
  border-radius: 8px;
  padding: 1rem;
  margin-bottom: 1rem;
  background-color: #fafafa;
}
.AdminPanel-PostHeader {
  display: flex;
  gap: 1.5rem;
  font-size: 0.85rem;
  color: #666;
  margin-bottom: 0.5rem;
  flex-wrap: wrap;
}
.AdminPanel-PostContent {
  font-size: 1rem;
  padding: 0.5rem 0;
  white-space: pre-wrap;
  word-break: break-all;
}
.AdminPanel-PostImages {
  display: flex;
  margin: 0.5rem 0;
}
.AdminPanel-PostActions {
  display: flex;
  gap: 0.5rem;
  margin-top: 0.5rem;
  justify-content: flex-end;
}
.AdminPanel-ProfileItem {
  border: 1px solid #e0e0e0;
  border-radius: 8px;
  padding: 1rem;
  margin-bottom: 1rem;
  background-color: #fafafa;
}
.AdminPanel-ProfileHeader {
  display: flex;
  gap: 1.5rem;
  font-size: 0.85rem;
  color: #666;
  margin-bottom: 0.75rem;
  flex-wrap: wrap;
}
.AdminPanel-ProfileData {
  margin-bottom: 0.75rem;
}
.AdminPanel-ProfileActions {
  display: flex;
  gap: 0.5rem;
  justify-content: flex-end;
}
</style>
