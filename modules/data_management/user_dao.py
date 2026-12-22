"""
用户数据访问对象 - 提供用户、医生和患者相关的数据库操作
"""

import logging
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime
from .base_dao import BaseDAO

# 配置日志
logger = logging.getLogger(__name__)

class UserDAO(BaseDAO):
    """用户数据访问对象类"""
    
    def __init__(self):
        """初始化用户DAO"""
        super().__init__('users', 'user_id')
    
    def find_by_username(self, username: str) -> Optional[Dict[str, Any]]:
        """根据用户名查找用户
        
        Args:
            username: 用户名
            
        Returns:
            Dict[str, Any]: 用户信息，如果没有找到则返回None
        """
        return self.find_by_criteria({'username': username}, limit=1, offset=0)[0] if self.find_by_criteria({'username': username}, limit=1, offset=0) else None
    
    def find_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        """根据邮箱查找用户
        
        Args:
            email: 邮箱地址
            
        Returns:
            Dict[str, Any]: 用户信息，如果没有找到则返回None
        """
        return self.find_by_criteria({'email': email}, limit=1, offset=0)[0] if self.find_by_criteria({'email': email}, limit=1, offset=0) else None
    
    def find_by_role(self, role: str, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """根据角色查找用户
        
        Args:
            role: 用户角色
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 用户列表
        """
        return self.find_by_criteria({'role': role}, limit=limit, offset=offset)
    
    def update_last_login(self, user_id: int) -> bool:
        """更新用户最后登录时间
        
        Args:
            user_id: 用户ID
            
        Returns:
            bool: 更新是否成功
        """
        return self.update(user_id, {'last_login': datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
    
    def change_password(self, user_id: int, hashed_password: str) -> bool:
        """更改用户密码
        
        Args:
            user_id: 用户ID
            hashed_password: 加密后的密码
            
        Returns:
            bool: 更新是否成功
        """
        return self.update(user_id, {'password': hashed_password})
    
    def activate_user(self, user_id: int) -> bool:
        """激活用户
        
        Args:
            user_id: 用户ID
            
        Returns:
            bool: 更新是否成功
        """
        return self.update(user_id, {'is_active': True})
    
    def deactivate_user(self, user_id: int) -> bool:
        """停用用户
        
        Args:
            user_id: 用户ID
            
        Returns:
            bool: 更新是否成功
        """
        return self.update(user_id, {'is_active': False})
    
    def search_users(self, search_term: str, limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
        """搜索用户
        
        Args:
            search_term: 搜索关键词
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 用户列表
        """
        query = """
        SELECT * FROM users 
        WHERE username LIKE %s OR email LIKE %s 
        OR first_name LIKE %s OR last_name LIKE %s
        LIMIT %s OFFSET %s
        """
        search_pattern = f"%{search_term}%"
        params = (search_pattern, search_pattern, search_pattern, search_pattern, limit, offset)
        
        try:
            return self.db.execute_query(query, params)
        except Exception as e:
            logger.error(f"Error searching users: {e}")
            return []


class DoctorDAO(BaseDAO):
    """医生数据访问对象类"""
    
    def __init__(self):
        """初始化医生DAO"""
        super().__init__('doctors', 'doctor_id')
    
    def find_with_user_info(self, doctor_id: Optional[int] = None, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """查询医生信息，包含用户基本信息
        
        Args:
            doctor_id: 医生ID，如果为None则查询所有医生
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 医生信息列表
        """
        query = """
        SELECT d.*, u.username, u.email, u.first_name, u.last_name, 
               u.gender, u.profile_image
        FROM doctors d
        JOIN users u ON d.user_id = u.user_id
        """
        
        params = []
        if doctor_id is not None:
            query += " WHERE d.doctor_id = %s"
            params.append(doctor_id)
        
        query += " LIMIT %s OFFSET %s"
        params.extend([limit, offset])
        
        try:
            return self.db.execute_query(query, tuple(params))
        except Exception as e:
            logger.error(f"Error finding doctors with user info: {e}")
            return []
    
    def find_by_specialization(self, specialization: str, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """根据专业查询医生
        
        Args:
            specialization: 专业领域
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 医生信息列表
        """
        return self.find_by_criteria({'specialization': specialization}, limit=limit, offset=offset)
    
    def find_by_department(self, department: str, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """根据科室查询医生
        
        Args:
            department: 科室名称
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 医生信息列表
        """
        return self.find_by_criteria({'department': department}, limit=limit, offset=offset)
    
    def find_top_rated(self, limit: int = 10) -> List[Dict[str, Any]]:
        """查询评分最高的医生
        
        Args:
            limit: 返回记录数量限制
            
        Returns:
            List[Dict[str, Any]]: 医生信息列表
        """
        query = """
        SELECT d.*, u.first_name, u.last_name, u.profile_image
        FROM doctors d
        JOIN users u ON d.user_id = u.user_id
        ORDER BY d.rating DESC
        LIMIT %s
        """
        
        try:
            return self.db.execute_query(query, (limit,))
        except Exception as e:
            logger.error(f"Error finding top rated doctors: {e}")
            return []
    
    def update_rating(self, doctor_id: int, new_rating: float) -> bool:
        """更新医生评分
        
        Args:
            doctor_id: 医生ID
            new_rating: 新评分
            
        Returns:
            bool: 更新是否成功
        """
        return self.update(doctor_id, {'rating': new_rating})
    
    def search_doctors(self, search_term: str, limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
        """搜索医生
        
        Args:
            search_term: 搜索关键词
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 医生信息列表
        """
        query = """
        SELECT d.*, u.first_name, u.last_name, u.email, u.profile_image
        FROM doctors d
        JOIN users u ON d.user_id = u.user_id
        WHERE d.specialization LIKE %s OR d.department LIKE %s
        OR u.first_name LIKE %s OR u.last_name LIKE %s
        LIMIT %s OFFSET %s
        """
        
        search_pattern = f"%{search_term}%"
        params = (search_pattern, search_pattern, search_pattern, search_pattern, limit, offset)
        
        try:
            return self.db.execute_query(query, params)
        except Exception as e:
            logger.error(f"Error searching doctors: {e}")
            return []


class PatientDAO(BaseDAO):
    """患者数据访问对象类"""
    
    def __init__(self):
        """初始化患者DAO"""
        super().__init__('patients', 'patient_id')
    
    def find_with_user_info(self, patient_id: Optional[int] = None, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """查询患者信息，包含用户基本信息
        
        Args:
            patient_id: 患者ID，如果为None则查询所有患者
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 患者信息列表
        """
        query = """
        SELECT p.*, u.username, u.email, u.first_name, u.last_name, 
               u.gender, u.date_of_birth, u.address, u.profile_image
        FROM patients p
        JOIN users u ON p.user_id = u.user_id
        """
        
        params = []
        if patient_id is not None:
            query += " WHERE p.patient_id = %s"
            params.append(patient_id)
        
        query += " LIMIT %s OFFSET %s"
        params.extend([limit, offset])
        
        try:
            return self.db.execute_query(query, tuple(params))
        except Exception as e:
            logger.error(f"Error finding patients with user info: {e}")
            return []
    
    def find_by_medical_record_number(self, mrn: str) -> Optional[Dict[str, Any]]:
        """根据病历号查询患者
        
        Args:
            mrn: 病历号
            
        Returns:
            Dict[str, Any]: 患者信息，如果没有找到则返回None
        """
        return self.find_by_criteria({'medical_record_number': mrn}, limit=1, offset=0)[0] if self.find_by_criteria({'medical_record_number': mrn}, limit=1, offset=0) else None
    
    def find_patients_by_doctor(self, doctor_id: int, limit: int = 1000, offset: int = 0) -> List[Dict[str, Any]]:
        """查询医生的患者
        
        Args:
            doctor_id: 医生ID
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 患者信息列表
        """
        query = """
        SELECT DISTINCT p.*, u.first_name, u.last_name
        FROM patients p
        JOIN users u ON p.user_id = u.user_id
        JOIN medical_cases mc ON p.patient_id = mc.patient_id
        WHERE mc.primary_doctor_id = %s
        LIMIT %s OFFSET %s
        """
        
        try:
            return self.db.execute_query(query, (doctor_id, limit, offset))
        except Exception as e:
            logger.error(f"Error finding patients by doctor: {e}")
            return []
    
    def search_patients(self, search_term: str, limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
        """搜索患者
        
        Args:
            search_term: 搜索关键词
            limit: 返回记录数量限制
            offset: 起始偏移量
            
        Returns:
            List[Dict[str, Any]]: 患者信息列表
        """
        query = """
        SELECT p.*, u.first_name, u.last_name, u.email
        FROM patients p
        JOIN users u ON p.user_id = u.user_id
        WHERE p.medical_record_number LIKE %s
        OR u.first_name LIKE %s OR u.last_name LIKE %s
        LIMIT %s OFFSET %s
        """
        
        search_pattern = f"%{search_term}%"
        params = (search_pattern, search_pattern, search_pattern, limit, offset)
        
        try:
            return self.db.execute_query(query, params)
        except Exception as e:
            logger.error(f"Error searching patients: {e}")
            return []
