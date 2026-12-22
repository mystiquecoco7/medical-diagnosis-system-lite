# test_pipeline.py
from modules.image_analysis.image_processor import MedicalImageProcessor
from modules.image_analysis.image_classifier import MedicalImageClassifier
import json
import os

def test_run():
    print("🚀 开始执行医学影像诊断联合测试...")
    
    processor = MedicalImageProcessor()
    classifier = MedicalImageClassifier()
    
    # 挑一张你测试集里的肺炎胸片路径
    test_image = "./data/raw/test/PNEUMONIA/person100_bacteria_475.jpeg" 
    
    if not os.path.exists(test_image):
        print(f"❌ 错误：找不到测试图片 {test_image}")
        return
    
    try:
        # 1. 统一输出目录
        output_dir = "./static/output"
        os.makedirs(output_dir, exist_ok=True)
        
        # 2. 影像预处理与对比度增强
        print("正在进行胸片逆光/对比度医疗级增强 (CLAHE)...")
        enhanced_matrix = processor.preprocess_xray(test_image)
        
        # 3. 调动神经网络进行 AI 诊断并提取 Grad-CAM 病变热力图
        print("正在调动 ResNet18 模型进行 AI 诊断并提取 Grad-CAM 病变热力图...")
        report = classifier.generate_report_and_annotation(enhanced_matrix, test_image, output_dir=output_dir)
        
        # ------------------ 🌟 核心修改：将诊断报告全部输出到同一个位置 ------------------
        filename = os.path.basename(test_image)
        base_name, _ = os.path.splitext(filename)
        
        # 定义统一位置的报告文件路径
        report_json_path = os.path.join(output_dir, f"report_{base_name}.json")
        report_txt_path = os.path.join(output_dir, f"report_{base_name}.txt")
        
        # 【输出一】：保存结构化 JSON 数据报告（未来供前端网页和 LangGraph 智能体直接读取）
        with open(report_json_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=4, ensure_ascii=False)
            
        # 【输出二】：保存医生打印版纯文本报告（最直观的临床病历文本结论）
        with open(report_txt_path, 'w', encoding='utf-8') as f:
            f.write("==================================================\n")
            f.write("                AI 辅助临床诊断报告               \n")
            f.write("==================================================\n")
            f.write(f"诊断状态: {report['status']}\n")
            f.write(f"肺炎置信度: {report['pneumonia_probability']}%\n")
            f.write(f"正常置信度: {report['normal_probability']}%\n")
            f.write(f"病变标注影像: {report['lesion_annotation_path']}\n")
            f.write("--------------------------------------------------\n")
            f.write("【影像表现】:\n")
            f.write(f"{report['diagnostic_report']['imaging_findings']}\n\n")
            f.write("【诊断结论】:\n")
            f.write(f"{report['diagnostic_report']['conclusion']}\n\n")
            f.write("【处置建议】:\n")
            f.write(f"{report['diagnostic_report']['suggestion']}\n")
            f.write("==================================================\n")

        # 4. 控制台打印提示
        print("\n================ 🎉 AI 辅助诊断详细报告 ================")
        print(json.dumps(report, indent=4, ensure_ascii=False))
        print("======================================================")
        
        print(f"\n📂 【一键归档成功】核心诊断报告资产已全部保存至：[{output_dir}/] 文件夹下：")
        print(f" 1. 彩色病变标注图 -> {report['lesion_annotation_path']}")
        print(f" 2. 结构化JSON报告 -> {report_json_path}")
        print(f" 3. 临床文本大类报告 -> {report_txt_path}")
        
    except Exception as e:
        print(f"❌ 测试运行失败，错误原因: {e}")

if __name__ == '__main__':
    test_run()