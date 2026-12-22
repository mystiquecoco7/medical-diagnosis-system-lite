"""
数据库连接模块 - 提供数据库连接和会话管理
"""

import os
import logging
from typing import Optional
import mysql.connector
from mysql.connector import pooling
from contextlib import contextmanager
import json

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class DatabaseConnection:
    """数据库连接管理类，使用连接池管理数据库连接"""
    
    _instance = None
    _pool = None
    
    def __new__(cls, *args, **kwargs):
        """单例模式实现"""
        if cls._instance is None:
            cls._instance = super(DatabaseConnection, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self, config_path: Optional[str] = None):
        """初始化数据库连接池
        
        Args:
            config_path: 配置文件路径，如果为None则使用环境变量或默认配置
        """
        if self._initialized:
            return
            
        self.config = self._load_config(config_path)
        self._create_pool()
        self._initialized = True
        
    def _load_config(self, config_path: Optional[str]) -> dict:
        """加载数据库配置
        
        从配置文件、环境变量或默认值加载数据库配置
        
        Args:
            config_path: 配置文件路径
            
        Returns:
            dict: 数据库配置字典
        """
        config = {
            'host': os.environ.get('DB_HOST', 'localhost'),
            'port': int(os.environ.get('DB_PORT', 3306)),
            'user': os.environ.get('DB_USER', 'root'),
            'password': os.environ.get('DB_PASSWORD', ''),
            'database': os.environ.get('DB_NAME', 'medical_diagnosis_system'),
            'pool_name': 'medical_diagnosis_pool',
            'pool_size': int(os.environ.get('DB_POOL_SIZE', 5)),
            'pool_reset_session': True,
            'charset': 'utf8mb4',
            'collation': 'utf8mb4_unicode_ci'
        }
        
        # 如果提供了配置文件，从文件加载配置
        if config_path and os.path.exists(config_path):
            try:
                with open(config_path, 'r') as f:
                    file_config = json.load(f)
                    config.update(file_config)
                logger.info(f"Loaded database configuration from {config_path}")
            except Exception as e:
                logger.error(f"Failed to load config from {config_path}: {e}")
                
        return config
    
    def _create_pool(self):
        """创建数据库连接池"""
        try:
            self._pool = pooling.MySQLConnectionPool(
                pool_name=self.config['pool_name'],
                pool_size=self.config['pool_size'],
                host=self.config['host'],
                port=self.config['port'],
                user=self.config['user'],
                password=self.config['password'],
                database=self.config['database'],
                charset=self.config['charset'],
                pool_reset_session=self.config['pool_reset_session']
            )
            logger.info(f"Created database connection pool with size {self.config['pool_size']}")
        except Exception as e:
            logger.error(f"Failed to create connection pool: {e}")
            raise
    
    @contextmanager
    def get_connection(self):
        """获取数据库连接
        
        使用上下文管理器模式，自动处理连接的获取和释放
        
        Yields:
            mysql.connector.connection.MySQLConnection: 数据库连接对象
        """
        conn = None
        try:
            conn = self._pool.get_connection()
            logger.debug("Acquired database connection from pool")
            yield conn
        except Exception as e:
            logger.error(f"Error getting connection from pool: {e}")
            raise
        finally:
            if conn:
                conn.close()
                logger.debug("Released database connection back to pool")
    
    @contextmanager
    def get_cursor(self, dictionary=True):
        """获取数据库游标
        
        使用上下文管理器模式，自动处理连接和游标的获取和释放
        
        Args:
            dictionary: 是否返回字典形式的结果，默认为True
            
        Yields:
            mysql.connector.cursor.MySQLCursor: 数据库游标对象
        """
        with self.get_connection() as conn:
            cursor = None
            try:
                cursor = conn.cursor(dictionary=dictionary)
                yield cursor
                conn.commit()
            except Exception as e:
                conn.rollback()
                logger.error(f"Database operation error: {e}")
                raise
            finally:
                if cursor:
                    cursor.close()
    
    def execute_query(self, query, params=None, dictionary=True):
        """执行查询并返回结果
        
        Args:
            query: SQL查询语句
            params: 查询参数
            dictionary: 是否返回字典形式的结果
            
        Returns:
            list: 查询结果列表
        """
        with self.get_cursor(dictionary=dictionary) as cursor:
            cursor.execute(query, params or ())
            return cursor.fetchall()
    
    def execute_one(self, query, params=None, dictionary=True):
        """执行查询并返回单个结果
        
        Args:
            query: SQL查询语句
            params: 查询参数
            dictionary: 是否返回字典形式的结果
            
        Returns:
            dict or tuple: 查询结果，如果没有结果则返回None
        """
        with self.get_cursor(dictionary=dictionary) as cursor:
            cursor.execute(query, params or ())
            return cursor.fetchone()
    
    def execute_update(self, query, params=None):
        """执行更新操作
        
        Args:
            query: SQL更新语句
            params: 更新参数
            
        Returns:
            int: 受影响的行数
        """
        with self.get_cursor() as cursor:
            cursor.execute(query, params or ())
            return cursor.rowcount
    
    def execute_many(self, query, params_list):
        """批量执行SQL操作
        
        Args:
            query: SQL语句
            params_list: 参数列表
            
        Returns:
            int: 受影响的行数
        """
        with self.get_cursor() as cursor:
            cursor.executemany(query, params_list)
            return cursor.rowcount
    
    def execute_transaction(self, queries_params):
        """执行事务
        
        Args:
            queries_params: 包含(query, params)元组的列表
            
        Returns:
            bool: 事务是否成功
        """
        with self.get_connection() as conn:
            cursor = None
            try:
                cursor = conn.cursor()
                for query, params in queries_params:
                    cursor.execute(query, params or ())
                conn.commit()
                return True
            except Exception as e:
                conn.rollback()
                logger.error(f"Transaction failed: {e}")
                raise
            finally:
                if cursor:
                    cursor.close()
    
    def close_pool(self):
        """关闭连接池"""
        if self._pool:
            # MySQL Connector/Python的连接池没有直接的关闭方法
            # 实际应用中应该在应用程序退出前调用此方法
            self._pool = None
            self._initialized = False
            logger.info("Database connection pool closed")


# 单例实例，方便导入
db_connection = DatabaseConnection()
