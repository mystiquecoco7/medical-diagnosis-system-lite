from ultralytics import YOLO
import os

def main():
    # ====== 第1步：超参数调优 ======
    print("🔍 开始超参数调优...")
    model = YOLO('yolov8s.pt')

    # 定义搜索空间（范围）
    space = {
        'lr0': (1e-4, 1e-2),
        'lrf': (0.01, 0.1),
        'momentum': (0.8, 0.98),
        'weight_decay': (0.0, 0.001),
        'warmup_epochs': (1.0, 5.0),
        'warmup_momentum': (0.5, 0.95),
        'warmup_bias_lr': (0.01, 0.1),
        'box': (5.0, 10.0),
        'cls': (0.5, 3.0),
        'mosaic': (0.0, 1.0),
        'mixup': (0.0, 0.3),
        'fliplr': (0.0, 0.5),
    }

    # 执行调优（试验次数根据资源调整，例如20次）
    tune_results = model.tune(
        data='chestx_det10.yaml',
        epochs=120,                 # 每次试验的轮数
        iterations=20,              # 尝试20组超参数
        batch=32,
        imgsz=640,
        device=0,
        workers=0,
        cache=False,
        amp=True,
        rect=True,
        project='models',
        name='tune_pneumonia',      # 调优结果存放目录
        exist_ok=True,
        space=space,
        patience=25,                # 早停耐心
    )

    # ====== 第2步：提取最佳超参数 ======
    # tune_results 是一个字典，包含最佳参数和对应指标
    best_params = tune_results['best_args']   # 最佳超参数字典
    best_metric = tune_results['best_metric'] # 最佳指标（如mAP50）

    print(f"✅ 调优完成！最佳 mAP: {best_metric:.4f}")
    print(f"📋 最佳超参数: {best_params}")

    # ====== 第3步：使用最佳超参数进行最终训练 ======
    print("🚀 开始最终训练（使用最佳超参数）...")
    final_model = YOLO('yolov8s.pt')   # 重新加载模型，避免调优时的状态影响
    final_model.train(
        data='chestx_det10.yaml',
        epochs=120,                     # 可以保持或增加最终训练的轮数
        imgsz=640,
        batch=32,
        patience=25,                    # 早停
        device=0,
        project='models',
        name='pneumonia_detector_best', # 最终模型保存名称
        exist_ok=True,
        workers=0,
        cache=False,
        amp=True,
        rect=True,
        # 传入最佳超参数（注意：有些参数如warmup_*需要与train兼容）
        **{k: v for k, v in best_params.items() if k in [
            'lr0', 'lrf', 'momentum', 'weight_decay',
            'warmup_epochs', 'warmup_momentum', 'warmup_bias_lr',
            'box', 'cls', 'mosaic', 'mixup', 'fliplr'
        ]}  # 只传递train()支持的参数，防止报错
    )

    print("🎉 全部完成！最终模型已保存至 models/best")

if __name__ == '__main__':
    main()