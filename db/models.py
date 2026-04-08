"""
SQLAlchemy 数据模型定义
"""
from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, Text, DateTime,
    ForeignKey, JSON, Boolean
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Project(Base):
    """项目：对应一个上传的 Excel 文件"""
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(256), nullable=False)
    file_path = Column(String(512))           # 上传文件的磁盘路径
    original_filename = Column(String(256))
    created_at = Column(DateTime, default=datetime.now)
    description = Column(Text, default="")

    sheets = relationship("Sheet", back_populates="project", cascade="all, delete-orphan")
    indicators = relationship("KeyIndicator", back_populates="project", cascade="all, delete-orphan")


class Sheet(Base):
    """工作表：Excel 中的每个 Sheet"""
    __tablename__ = "sheets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    name = Column(String(256), nullable=False)       # Sheet 原始名称
    sheet_type = Column(String(128), default="unknown")  # LLM 识别的类型
    sheet_type_confirmed = Column(Boolean, default=False)  # 用户是否已确认
    row_count = Column(Integer, default=0)
    col_count = Column(Integer, default=0)
    # LLM 识别到的字段映射，存 JSON：{"收入": "D5", "成本": "D10", ...}
    field_mapping = Column(JSON, default=dict)
    # 表头行索引（0-based）
    header_row = Column(Integer, default=0)
    sort_order = Column(Integer, default=0)  # 展示顺序

    project = relationship("Project", back_populates="sheets")
    cells = relationship("CellData", back_populates="sheet", cascade="all, delete-orphan")


class CellData(Base):
    """单元格数据：存储每个非空单元格的值与公式"""
    __tablename__ = "cell_data"

    id = Column(Integer, primary_key=True, autoincrement=True)
    sheet_id = Column(Integer, ForeignKey("sheets.id"), nullable=False)
    row = Column(Integer, nullable=False)    # 0-based
    col = Column(Integer, nullable=False)    # 0-based
    value = Column(Text)                     # 单元格展示值（字符串化）
    raw_type = Column(String(32))            # 原始类型：str/int/float/datetime/None
    formula = Column(Text)                   # Excel 公式（如果有）
    is_merged = Column(Boolean, default=False)

    sheet = relationship("Sheet", back_populates="cells")


class KeyIndicator(Base):
    """关键财务指标：从报表中提取的核心指标"""
    __tablename__ = "key_indicators"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    name = Column(String(128), nullable=False)   # 指标名称，如 "资本金IRR"
    value = Column(Float)
    unit = Column(String(32), default="")        # 单位，如 "%", "万元"
    year = Column(Integer)                        # 对应年份（可选，用于时序指标）
    period_label = Column(String(64))            # 期间标签，如 "合作期第9年"
    category = Column(String(64), default="")    # 分类：收益类/成本类/投资类

    project = relationship("Project", back_populates="indicators")
