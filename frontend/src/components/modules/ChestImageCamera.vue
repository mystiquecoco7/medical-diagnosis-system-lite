<script>
import { markRaw } from 'vue';

const MAX_IMAGE_BYTES = 12 * 1024 * 1024;
const MAX_IMAGE_PIXELS = 16_000_000;

export default {
  name: 'ChestImageCamera',
  emits: ['capture', 'close'],
  data() {
    return {
      stream: null,
      devices: [],
      deviceId: '',
      requestId: 0,
      loading: false,
      ready: false,
      capturing: false,
      error: '',
    };
  },
  methods: {
    releaseStream() {
      this.stream?.getTracks().forEach(track => track.stop());
      this.stream = null;
      if (this.$refs.video) this.$refs.video.srcObject = null;
      this.ready = false;
    },
    stopCamera() {
      ++this.requestId;
      this.releaseStream();
      this.loading = false;
      this.capturing = false;
    },
    closeCamera() {
      this.stopCamera();
      this.$emit('close');
    },
    async startCamera(deviceId = '') {
      const requestId = ++this.requestId;
      this.releaseStream();
      this.error = '';
      this.deviceId = deviceId;
      this.loading = true;
      const mediaDevices = navigator.mediaDevices;
      try {
        if (!mediaDevices?.getUserMedia) {
          this.error = '当前页面无法使用摄像头，请通过 localhost 或 HTTPS 访问，或改用本地上传。';
          return;
        }
        const video = {
          width: { ideal: 1920 },
          height: { ideal: 1080 },
          ...(deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: 'environment' } }),
        };
        const stream = await mediaDevices.getUserMedia({ audio: false, video });
        if (requestId !== this.requestId) {
          stream.getTracks().forEach(track => track.stop());
          return;
        }
        this.stream = markRaw(stream);
        const player = this.$refs.video;
        if (!player) {
          this.releaseStream();
          return;
        }
        player.srcObject = stream;
        const track = stream.getVideoTracks()[0];
        track?.addEventListener?.('ended', () => {
          if (requestId !== this.requestId) return;
          this.stopCamera();
          this.error = '摄像头连接已中断，请重新连接或选择本地文件。';
        });
        await player.play();
        if (requestId !== this.requestId || !this.stream) return;
        this.updateReadiness();
        this.deviceId = track?.getSettings?.().deviceId || deviceId;
        // Device names are usually available only after camera permission is granted.
        try {
          const devices = await mediaDevices.enumerateDevices?.();
          if (requestId === this.requestId && devices) {
            this.devices = devices.filter(device => device.kind === 'videoinput' && device.deviceId);
          }
        } catch {
          // The current camera can still be used when device enumeration fails.
        }
      } catch (error) {
        if (requestId !== this.requestId) return;
        this.releaseStream();
        const messages = {
          NotAllowedError: '未获得摄像头权限。请在浏览器中允许本网页使用摄像头后重试。',
          NotFoundError: '未检测到摄像头，请连接设备后重试。',
          NotReadableError: '摄像头可能被其他应用占用，请关闭占用程序后重试。',
          OverconstrainedError: '所选摄像头不可用，请切换设备。',
        };
        this.error = messages[error?.name] || '无法启动摄像头，请重试或改用本地上传。';
      } finally {
        if (requestId === this.requestId) this.loading = false;
      }
    },
    updateReadiness() {
      const video = this.$refs.video;
      this.ready = Boolean(this.stream && video?.videoWidth && video?.videoHeight && video.readyState >= 2);
    },
    capturePhoto() {
      const video = this.$refs.video;
      if (!this.ready || this.loading || this.capturing || !video?.videoWidth || !video?.videoHeight) return;
      this.capturing = true;
      const requestId = this.requestId;
      const canvas = document.createElement('canvas');
      const scale = Math.min(1, Math.sqrt(MAX_IMAGE_PIXELS / (video.videoWidth * video.videoHeight)));
      canvas.width = Math.max(1, Math.floor(video.videoWidth * scale));
      canvas.height = Math.max(1, Math.floor(video.videoHeight * scale));
      try {
        const context = canvas.getContext('2d');
        if (!context) throw new Error('Canvas is not available');
        context.drawImage(video, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(blob => {
          if (requestId !== this.requestId) return;
          this.capturing = false;
          if (!blob || blob.size > MAX_IMAGE_BYTES) {
            this.error = '拍摄图片无效或超过 12 MiB，请重新拍摄。';
            return;
          }
          this.stopCamera();
          this.$emit('capture', new File([blob], '摄像头拍摄.jpg', { type: 'image/jpeg' }));
        }, 'image/jpeg', 0.95);
      } catch {
        this.capturing = false;
        this.error = '暂时无法拍摄，请重新连接摄像头后重试。';
      }
    },
  },
  beforeUnmount() {
    this.stopCamera();
  },
};
</script>

<template>
  <el-dialog
    :model-value="true"
    title="摄像头拍摄胸片"
    width="min(720px, 94vw)"
    :close-on-click-modal="false"
    @opened="startCamera()"
    @close="closeCamera"
  >
    <div class="camera-toolbar">
      <label v-if="devices.length > 1" class="camera-selector">
        摄像头
        <select :value="deviceId" :disabled="loading || capturing" @change="startCamera($event.target.value)">
          <option value="">默认摄像头</option>
          <option v-for="(device, index) in devices" :key="device.deviceId" :value="device.deviceId">
            {{ device.label || `摄像头 ${index + 1}` }}
          </option>
        </select>
      </label>
    </div>
    <div class="camera-preview">
      <video ref="video" autoplay muted playsinline aria-label="摄像头实时预览" @loadeddata="updateReadiness" @canplay="updateReadiness"></video>
      <p v-if="loading" class="camera-overlay" role="status">正在连接摄像头，请允许浏览器权限…</p>
      <p v-else-if="!ready" class="camera-overlay">等待摄像头画面</p>
    </div>
    <p v-if="error" class="camera-error" role="alert">{{ error }}</p>
    <p class="camera-hint">请将已有胸片完整放入画面，避免反光、模糊和裁切。原始数字胸片优先使用。</p>
    <template #footer>
      <el-button @click="closeCamera">取消</el-button>
      <el-button v-if="!ready && !loading" @click="startCamera(deviceId)">重新连接</el-button>
      <el-button type="primary" :disabled="!ready || loading || capturing" :loading="capturing" @click="capturePhoto">
        拍摄并使用
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.camera-toolbar { display: flex; margin-bottom: .6rem; }
.camera-selector { display: flex; gap: .5rem; align-items: center; min-width: 0; }
.camera-selector select { max-width: min(360px, 65vw); padding: .4rem; border: 1px solid #d5dbe5; border-radius: 5px; color: #334155; }
.camera-preview { position: relative; background: #18202c; border-radius: 8px; overflow: hidden; min-height: 150px; }
.camera-preview video { display: block; width: 100%; max-height: 55vh; aspect-ratio: 4 / 3; object-fit: contain; }
.camera-overlay { position: absolute; inset: 0; display: grid; place-items: center; margin: 0; padding: 1rem; color: #e6edf7; text-align: center; }
.camera-error { margin: .8rem 0 0; color: #b42318; line-height: 1.5; }
.camera-hint { margin: .7rem 0 0; color: #64748b; font-size: .85rem; line-height: 1.5; }
</style>
