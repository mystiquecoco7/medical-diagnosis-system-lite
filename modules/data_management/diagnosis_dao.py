"""
诊断和治疗数据访问对象 - 提供诊断、治疗计划和处方相关的数据库操作
"""

import logging
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime
from .base_dao import BaseDAO

# 配置日志
logger = logging.getLogger(__name__)

class DiagnosisDAO(BaseDAO):
    """诊断数据访问对象类"""
    
    def __init__(self):
        """初始化诊断DAO"""
        super().__init__('diagnoses', 'diagnosis_id')
    
    def find_by_case(self, case_id: int, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """查询案例的诊断记录
        
        Args:
            case_id: 案例ID
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 诊断记录列表
        """
        return self.find_by_criteria({'case_id': case_id}, limit=limit, offset=offset, 
                                    order_by='diagnosis_date', order_direction='DESC')
    
    def find_by_doctor(self, doctor_id: int, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """查询医生的诊断记录
        
        Args:
            doctor_id: 医生ID
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 诊断记录列表
        """
        return self.find_by_criteria({'doctor_id': doctor_id}, limit=limit, offset=offset, 
                                    order_by='diagnosis_date', order_direction='DESC')
    
    def find_with_case_info(self, diagnosis_id: int) -> Optional[Dict[str, Any]]:
        """查询诊断记录，包含案例和患者信息
        
        Args:
            diagnosis_id: 诊断ID
            
        Returns:
            Dict[str, Any]: 诊断记录及相关信息，如果没有找到则返回None
        """
        query = """
        SELECT d.*, mc.title as case_title, mc.status as case_status,
               p.medical_record_number, 
               pu.first_name as patient_first_name, 
               pu.last_name as patient_last_name,
               doc.specialization, 
               du.first_name as doctor_first_name, 
               du.last_name as doctor_last_name
        FROM diagnoses d
        JOIN medical_cases mc ON d.case_id = mc.case_id
        JOIN patients p ON mc.patient_id = p.patient_id
        JOIN users pu ON p.user_id = pu.user_id
        JOIN doctors doc ON d.doctor_id = doc.doctor_id
        JOIN users du ON doc.user_id = du.user_id
        WHERE d.diagnosis_id = %s
        """
        
        try:
            return self.db.execute_one(query, (diagnosis_id,))
        except Exception as e:
            logger.error(f"Error finding diagnosis with case info: {e}")
            return None
    
    def find_by_condition(self, condition: str, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """根据诊断条件查询诊断记录
        
        Args:
            condition: 诊断条件
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 诊断记录列表
        """
        query = """
        SELECT d.*, mc.title as case_title,
               pu.first_name as patient_first_name, 
               pu.last_name as patient_last_name
        FROM diagnoses d
        JOIN medical_cases mc ON d.case_id = mc.case_id
        JOIN patients p ON mc.patient_id = p.patient_id
        JOIN users pu ON p.user_id = pu.user_id
        WHERE d.diagnosis LIKE %s
        ORDER BY d.diagnosis_date DESC
        LIMIT %s OFFSET %s
        """
        
        try:
            return self.db.execute_query(query, (f"%{condition}%", limit, offset))
        except Exception as e:
            logger.error(f"Error finding diagnosis by condition: {e}")
            return []
    
    def find_latest_diagnoses(self, limit: int = 10) -> List[Dict[str, Any]]:
        """查询最新的诊断记录
        
        Args:
            limit: 返回记录数量限制
            
        Returns:
            List[Dict[str, Any]]: 诊断记录列表
        """
        query = """
        SELECT d.*, mc.title as case_title,
               pu.first_name as patient_first_name, 
               pu.last_name as patient_last_name,
               du.first_name as doctor_first_name, 
               du.last_name as doctor_last_name
        FROM diagnoses d
        JOIN medical_cases mc ON d.case_id = mc.case_id
        JOIN patients p ON mc.patient_id = p.patient_id
        JOIN users pu ON p.user_id = pu.user_id
        JOIN doctors doc ON d.doctor_id = doc.doctor_id
        JOIN users du ON doc.user_id = du.user_id
        ORDER BY d.diagnosis_date DESC
        LIMIT %s
        """
        
        try:
            return self.db.execute_query(query, (limit,))
        except Exception as e:
            logger.error(f"Error finding latest diagnoses: {e}")
            return []
    
    def count_diagnoses_by_condition(self) -> Dict[str, int]:
        """统计各诊断条件的数量
        
        Returns:
            Dict[str, int]: 诊断条件及对应的数量
        """
        query = """
        SELECT diagnosis, COUNT(*) as count
        FROM diagnoses
        GROUP BY diagnosis
        ORDER BY count DESC
        LIMIT 20
        """
        
        try:
            results = self.db.execute_query(query)
            return {result['diagnosis']: result['count'] for result in results}
        except Exception as e:
            logger.error(f"Error counting diagnoses by condition: {e}")
            return {}


class TreatmentPlanDAO(BaseDAO):
    """治疗计划数据访问对象类"""
    
    def __init__(self):
        """初始化治疗计划DAO"""
        super().__init__('treatment_plans', 'plan_id')
    
    def find_by_diagnosis(self, diagnosis_id: int) -> Optional[Dict[str, Any]]:
        """查询诊断的治疗计划
        
        Args:
            diagnosis_id: 诊断ID
            
        Returns:
            Dict[str, Any]: 治疗计划，如果没有找到则返回None
        """
        return self.find_by_criteria({'diagnosis_id': diagnosis_id}, limit=1, offset=0)[0] if self.find_by_criteria({'diagnosis_id': diagnosis_id}, limit=1, offset=0) else None
    
    def find_by_case(self, case_id: int, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """查询案例的治疗计划
        
        Args:
            case_id: 案例ID
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 治疗计划列表
        """
        query = """
        SELECT tp.*
        FROM treatment_plans tp
        JOIN diagnoses d ON tp.diagnosis_id = d.diagnosis_id
        WHERE d.case_id = %s
        ORDER BY tp.created_at DESC
        LIMIT %s OFFSET %s
        """
        
        try:
            return self.db.execute_query(query, (case_id, limit, offset))
        except Exception as e:
            logger.error(f"Error finding treatment plans by case: {e}")
            return []
    
    def find_by_doctor(self, doctor_id: int, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """查询医生的治疗计划
        
        Args:
            doctor_id: 医生ID
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 治疗计划列表
        """
        query = """
        SELECT tp.*
        FROM treatment_plans tp
        JOIN diagnoses d ON tp.diagnosis_id = d.diagnosis_id
        WHERE d.doctor_id = %s
        ORDER BY tp.created_at DESC
        LIMIT %s OFFSET %s
        """
        
        try:
            return self.db.execute_query(query, (doctor_id, limit, offset))
        except Exception as e:
            logger.error(f"Error finding treatment plans by doctor: {e}")
            return []
    
    def find_with_details(self, plan_id: int) -> Optional[Dict[str, Any]]:
        """查询治疗计划详情，包含诊断和患者信息
        
        Args:
            plan_id: 治疗计划ID
            
        Returns:
            Dict[str, Any]: 治疗计划详情，如果没有找到则返回None
        """
        query = """
        SELECT tp.*, d.diagnosis, d.diagnosis_date,
               mc.title as case_title, mc.status as case_status,
               p.medical_record_number, 
               pu.first_name as patient_first_name, 
               pu.last_name as patient_last_name,
               doc.specialization, 
               du.first_name as doctor_first_name, 
               du.last_name as doctor_last_name
        FROM treatment_plans tp
        JOIN diagnoses d ON tp.diagnosis_id = d.diagnosis_id
        JOIN medical_cases mc ON d.case_id = mc.case_id
        JOIN patients p ON mc.patient_id = p.patient_id
        JOIN users pu ON p.user_id = pu.user_id
        JOIN doctors doc ON d.doctor_id = doc.doctor_id
        JOIN users du ON doc.user_id = du.user_id
        WHERE tp.plan_id = %s
        """
        
        try:
            return self.db.execute_one(query, (plan_id,))
        except Exception as e:
            logger.error(f"Error finding treatment plan with details: {e}")
            return None
    
    def update_plan_status(self, plan_id: int, status: str) -> bool:
        """更新治疗计划状态
        
        Args:
            plan_id: 治疗计划ID
            status: 新状态
            
        Returns:
            bool: 更新是否成功
        """
        return self.update(plan_id, {'status': status, 'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
    
    def find_latest_plans(self, limit: int = 10) -> List[Dict[str, Any]]:
        """查询最新的治疗计划
        
        Args:
            limit: 返回记录数量限制
            
        Returns:
            List[Dict[str, Any]]: 治疗计划列表
        """
        query = """
        SELECT tp.*, d.diagnosis,
               pu.first_name as patient_first_name, 
               pu.last_name as patient_last_name,
               du.first_name as doctor_first_name, 
               du.last_name as doctor_last_name
        FROM treatment_plans tp
        JOIN diagnoses d ON tp.diagnosis_id = d.diagnosis_id
        JOIN medical_cases mc ON d.case_id = mc.case_id
        JOIN patients p ON mc.patient_id = p.patient_id
        JOIN users pu ON p.user_id = pu.user_id
        JOIN doctors doc ON d.doctor_id = doc.doctor_id
        JOIN users du ON doc.user_id = du.user_id
        ORDER BY tp.created_at DESC
        LIMIT %s
        """
        
        try:
            return self.db.execute_query(query, (limit,))
        except Exception as e:
            logger.error(f"Error finding latest treatment plans: {e}")
            return []


class PrescriptionDAO(BaseDAO):
    """处方数据访问对象类"""
    
    def __init__(self):
        """初始化处方DAO"""
        super().__init__('prescriptions', 'prescription_id')
    
    def find_by_treatment_plan(self, plan_id: int, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """查询治疗计划的处方
        
        Args:
            plan_id: 治疗计划ID
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 处方列表
        """
        return self.find_by_criteria({'plan_id': plan_id}, limit=limit, offset=offset, 
                                    order_by='created_at', order_direction='DESC')
    
    def find_by_patient(self, patient_id: int, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """查询患者的处方
        
        Args:
            patient_id: 患者ID
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 处方列表
        """
        query = """
        SELECT pr.*
        FROM prescriptions pr
        JOIN treatment_plans tp ON pr.plan_id = tp.plan_id
        JOIN diagnoses d ON tp.diagnosis_id = d.diagnosis_id
        JOIN medical_cases mc ON d.case_id = mc.case_id
        WHERE mc.patient_id = %s
        ORDER BY pr.created_at DESC
        LIMIT %s OFFSET %s
        """
        
        try:
            return self.db.execute_query(query, (patient_id, limit, offset))
        except Exception as e:
            logger.error(f"Error finding prescriptions by patient: {e}")
            return []
    
    def find_by_doctor(self, doctor_id: int, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """查询医生开具的处方
        
        Args:
            doctor_id: 医生ID
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 处方列表
        """
        query = """
        SELECT pr.*
        FROM prescriptions pr
        JOIN treatment_plans tp ON pr.plan_id = tp.plan_id
        JOIN diagnoses d ON tp.diagnosis_id = d.diagnosis_id
        WHERE d.doctor_id = %s
        ORDER BY pr.created_at DESC
        LIMIT %s OFFSET %s
        """
        
        try:
            return self.db.execute_query(query, (doctor_id, limit, offset))
        except Exception as e:
            logger.error(f"Error finding prescriptions by doctor: {e}")
            return []
    
    def find_with_details(self, prescription_id: int) -> Optional[Dict[str, Any]]:
        """查询处方详情，包含治疗计划、诊断和患者信息
        
        Args:
            prescription_id: 处方ID
            
        Returns:
            Dict[str, Any]: 处方详情，如果没有找到则返回None
        """
        query = """
        SELECT pr.*, tp.plan_name, tp.description as plan_description,
               d.diagnosis, d.diagnosis_date,
               mc.title as case_title,
               p.medical_record_number, 
               pu.first_name as patient_first_name, 
               pu.last_name as patient_last_name,
               doc.specialization, 
               du.first_name as doctor_first_name, 
               du.last_name as doctor_last_name
        FROM prescriptions pr
        JOIN treatment_plans tp ON pr.plan_id = tp.plan_id
        JOIN diagnoses d ON tp.diagnosis_id = d.diagnosis_id
        JOIN medical_cases mc ON d.case_id = mc.case_id
        JOIN patients p ON mc.patient_id = p.patient_id
        JOIN users pu ON p.user_id = pu.user_id
        JOIN doctors doc ON d.doctor_id = doc.doctor_id
        JOIN users du ON doc.user_id = du.user_id
        WHERE pr.prescription_id = %s
        """
        
        try:
            return self.db.execute_one(query, (prescription_id,))
        except Exception as e:
            logger.error(f"Error finding prescription with details: {e}")
            return None
    
    def update_prescription_status(self, prescription_id: int, status: str) -> bool:
        """更新处方状态
        
        Args:
            prescription_id: 处方ID
            status: 新状态
            
        Returns:
            bool: 更新是否成功
        """
        return self.update(prescription_id, {'status': status, 'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
    
    def find_latest_prescriptions(self, limit: int = 10) -> List[Dict[str, Any]]:
        """查询最新的处方
        
        Args:
            limit: 返回记录数量限制
            
        Returns:
            List[Dict[str, Any]]: 处方列表
        """
        query = """
        SELECT pr.*, 
               pu.first_name as patient_first_name, 
               pu.last_name as patient_last_name,
               du.first_name as doctor_first_name, 
               du.last_name as doctor_last_name
        FROM prescriptions pr
        JOIN treatment_plans tp ON pr.plan_id = tp.plan_id
        JOIN diagnoses d ON tp.diagnosis_id = d.diagnosis_id
        JOIN medical_cases mc ON d.case_id = mc.case_id
        JOIN patients p ON mc.patient_id = p.patient_id
        JOIN users pu ON p.user_id = pu.user_id
        JOIN doctors doc ON d.doctor_id = doc.doctor_id
        JOIN users du ON doc.user_id = du.user_id
        ORDER BY pr.created_at DESC
        LIMIT %s
        """
        
        try:
            return self.db.execute_query(query, (limit,))
        except Exception as e:
            logger.error(f"Error finding latest prescriptions: {e}")
            return []
    
    def count_prescriptions_by_medication(self) -> Dict[str, int]:
        """统计各药品的处方数量
        
        Returns:
            Dict[str, int]: 药品名称及对应的处方数量
        """
        query = """
        SELECT medication_name, COUNT(*) as count
        FROM prescriptions
        GROUP BY medication_name
        ORDER BY count DESC
        LIMIT 20
        """
        
        try:
            results = self.db.execute_query(query)
            return {result['medication_name']: result['count'] for result in results}
        except Exception as e:
            logger.error(f"Error counting prescriptions by medication: {e}")
            return {}
