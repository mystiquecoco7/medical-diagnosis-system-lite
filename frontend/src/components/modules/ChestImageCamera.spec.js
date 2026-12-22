import { mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ChestImageCamera from './ChestImageCamera.vue';

function makeStream(deviceId) {
  const track = {
    stop: vi.fn(),
    getSettings: () => ({ deviceId }),
    addEventListener: vi.fn(),
  };
  return { track, getTracks: () => [track], getVideoTracks: () => [track] };
}

const originalMediaDevices = Object.getOwnPropertyDescriptor(navigator, 'mediaDevices');
let view;
let getUserMedia;
let enumerateDevices;

function render() {
  const wrapper = mount(ChestImageCamera, {
    global: {
      stubs: {
        ElDialog: { template: '<div><slot /><slot name="footer" /></div>' },
        ElButton: { props: ['disabled'], template: '<button :disabled="disabled"><slot /></button>' },
      },
    },
  });
  const video = wrapper.get('video').element;
  Object.defineProperties(video, {
    videoWidth: { configurable: true, value: 1920 },
    videoHeight: { configurable: true, value: 1080 },
    readyState: { configurable: true, value: 4 },
  });
  return wrapper;
}

describe('chest image camera', () => {
  beforeEach(() => {
    getUserMedia = vi.fn();
    enumerateDevices = vi.fn().mockResolvedValue([]);
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia, enumerateDevices },
    });
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue();
  });

  afterEach(() => {
    if (view) view.unmount();
    view = undefined;
    vi.restoreAllMocks();
    if (originalMediaDevices) {
      Object.defineProperty(navigator, 'mediaDevices', originalMediaDevices);
    } else {
      delete navigator.mediaDevices;
    }
  });

  it('captures one local photo only after the camera is deliberately opened and releases its tracks', async () => {
    const stream = makeStream('camera1');
    getUserMedia.mockResolvedValue(stream);
    view = render();
    expect(getUserMedia).not.toHaveBeenCalled();
    await view.vm.startCamera();
    expect(getUserMedia).toHaveBeenCalledWith(expect.objectContaining({ audio: false }));
    expect(view.vm.ready).toBe(true);

    const drawImage = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({ drawImage });
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(callback => {
      callback(new Blob(['image'], { type: 'image/jpeg' }));
    });
    const capture = view.findAll('button').find(button => button.text() === '拍摄并使用');
    await capture.trigger('click');
    expect(drawImage).toHaveBeenCalledOnce();
    const file = view.emitted('capture')[0][0];
    expect(file).toBeInstanceOf(File);
    expect(file.type).toBe('image/jpeg');
    expect(stream.track.stop).toHaveBeenCalledOnce();
  });

  it('shows permission errors and allows closing without a captured image', async () => {
    getUserMedia.mockRejectedValue(new DOMException('denied', 'NotAllowedError'));
    view = render();
    await view.vm.startCamera();
    expect(view.get('[role="alert"]').text()).toContain('未获得摄像头权限');
    const capture = view.findAll('button').find(button => button.text() === '拍摄并使用');
    expect(capture.element.disabled).toBe(true);
    await view.findAll('button').find(button => button.text() === '取消').trigger('click');
    expect(view.emitted('close')).toHaveLength(1);
    expect(view.emitted('capture')).toBeUndefined();
  });

  it('stops a stream that arrives after the dialog was closed', async () => {
    let resolvePermission;
    getUserMedia.mockReturnValue(new Promise(resolve => { resolvePermission = resolve; }));
    view = render();
    const pending = view.vm.startCamera();
    view.unmount();
    view = undefined;
    const stream = makeStream('late-device');
    resolvePermission(stream);
    await pending;
    expect(stream.track.stop).toHaveBeenCalledOnce();
  });

  it('switches to the selected external camera and releases both streams', async () => {
    const first = makeStream('internal');
    const second = makeStream('usb');
    getUserMedia.mockResolvedValueOnce(first).mockResolvedValueOnce(second);
    enumerateDevices.mockResolvedValue([
      { kind: 'videoinput', deviceId: 'internal', label: '内置摄像头' },
      { kind: 'videoinput', deviceId: 'usb', label: 'USB 摄像头' },
    ]);
    view = render();
    await view.vm.startCamera();
    await view.get('select').setValue('usb');
    await vi.waitFor(() => expect(view.vm.ready).toBe(true));
    expect(getUserMedia.mock.calls[1][0].video.deviceId).toEqual({ exact: 'usb' });
    expect(first.track.stop).toHaveBeenCalledOnce();
    view.unmount();
    view = undefined;
    expect(second.track.stop).toHaveBeenCalledOnce();
  });
});
