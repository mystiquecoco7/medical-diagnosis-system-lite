# test_multimodal_agents.py
import json
from utils.logger import start_system_banner, medical_log
from modules.text_analysis.clinical_text_analyzer import ClinicalTextAnalyzer
from modules.diagnosis_engine.agents import MedicalAgentBrain

def run_local_test():
    # 1. 打印系统启动标头
    start_system_banner(version="v1.0.0-SiliconFlow")
    
    # 2. 初始化核心组件
    rule_analyzer = ClinicalTextAnalyzer()
    llm_brain = MedicalAgentBrain() # 默认直接调用我们在 agents.py 里配好的硅基流动凭证
    
    # 3. 模拟前端传来的多模态核心数据
    mock_resnet_score = 88.7  
    mock_patient_voice = "医生，我发烧三天了，量体温有38.8度。咳嗽得厉害，今天吐出来的痰有点黄，胸口还闷得慌。"
    
    # ==================== 智能体节点 1：传统文本规则解析 ====================
    medical_log("▶ 启动第一道防线：临床病历 NLP 文本规则分析...", "workflow")
    rule_report = rule_analyzer.analyze_symptoms(mock_patient_voice)
    
    # ==================== 智能体节点 2：大模型多模态联合会诊 ====================
    combined_text_input = (
        f"【患者原始诉求】: {mock_patient_voice}\n"
        f"【规则提取症状】: {rule_report['extracted_vitals']['detected_symptoms']}\n"
        f"【规则初筛提示】: {rule_report['preliminary_assessment']['advice']}"
    )
    
    llm_report = llm_brain.run_joint_consultation(
        resnet_score=mock_resnet_score, 
        patient_complaint=combined_text_input
    )
    
    # 4. 组装输出最终的大报告
    final_system_output = {
        "rule_based_nlp_layer": rule_report,
        "llm_agent_consensus_layer": llm_report
    }
    
    print("\n" + "================ 🌟 多模态系统最终多维度会诊报告 🌟 ================")
    print(json.dumps(final_system_output, indent=4, ensure_ascii=False))
    print("========================================================================\n")

if __name__ == "__main__":
    run_local_test()