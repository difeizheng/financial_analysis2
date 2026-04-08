"""
SQLite 数据库管理：初始化、CRUD 操作
"""
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from db.models import Base, Project, Sheet, CellData, KeyIndicator
from config import DB_PATH

# 确保 db 目录存在
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(f"sqlite:///{DB_PATH}", echo=False)
SessionLocal = sessionmaker(bind=engine)


def init_db():
    """创建所有表（首次运行时调用）"""
    Base.metadata.create_all(engine)


def get_session() -> Session:
    return SessionLocal()


# ─── Project ──────────────────────────────────────────────────────────────────

def create_project(name: str, file_path: str, original_filename: str, description: str = "") -> Project:
    with get_session() as s:
        p = Project(
            name=name,
            file_path=file_path,
            original_filename=original_filename,
            description=description,
        )
        s.add(p)
        s.commit()
        s.refresh(p)
        return p


def get_all_projects() -> list[Project]:
    with get_session() as s:
        return s.query(Project).order_by(Project.created_at.desc()).all()


def get_project(project_id: int) -> Project | None:
    with get_session() as s:
        return s.get(Project, project_id)


def delete_project(project_id: int):
    with get_session() as s:
        p = s.get(Project, project_id)
        if p:
            s.delete(p)
            s.commit()


# ─── Sheet ────────────────────────────────────────────────────────────────────

def upsert_sheets(project_id: int, sheet_infos: list[dict]) -> list[Sheet]:
    """批量创建或更新工作表记录，返回 Sheet 列表"""
    with get_session() as s:
        sheets = []
        for idx, info in enumerate(sheet_infos):
            sheet = Sheet(
                project_id=project_id,
                name=info["name"],
                sheet_type=info.get("sheet_type", "unknown"),
                sheet_type_confirmed=info.get("confirmed", False),
                row_count=info.get("row_count", 0),
                col_count=info.get("col_count", 0),
                field_mapping=info.get("field_mapping", {}),
                header_row=info.get("header_row", 0),
                sort_order=idx,
            )
            s.add(sheet)
            sheets.append(sheet)
        s.commit()
        for sheet in sheets:
            s.refresh(sheet)
        return sheets


def get_sheets(project_id: int) -> list[Sheet]:
    with get_session() as s:
        return (
            s.query(Sheet)
            .filter(Sheet.project_id == project_id)
            .order_by(Sheet.sort_order)
            .all()
        )


def update_sheet_type(sheet_id: int, sheet_type: str, field_mapping: dict, confirmed: bool = True):
    with get_session() as s:
        sheet = s.get(Sheet, sheet_id)
        if sheet:
            sheet.sheet_type = sheet_type
            sheet.field_mapping = field_mapping
            sheet.sheet_type_confirmed = confirmed
            s.commit()


# ─── CellData ─────────────────────────────────────────────────────────────────

def bulk_insert_cells(sheet_id: int, cells: list[dict]):
    """批量插入单元格数据，cells 为 dict 列表"""
    with get_session() as s:
        objs = [
            CellData(
                sheet_id=sheet_id,
                row=c["row"],
                col=c["col"],
                value=c.get("value"),
                raw_type=c.get("raw_type", "str"),
                formula=c.get("formula"),
                is_merged=c.get("is_merged", False),
            )
            for c in cells
        ]
        s.bulk_save_objects(objs)
        s.commit()


def get_cells(sheet_id: int) -> list[CellData]:
    with get_session() as s:
        return s.query(CellData).filter(CellData.sheet_id == sheet_id).all()


# ─── KeyIndicator ─────────────────────────────────────────────────────────────

def upsert_indicators(project_id: int, indicators: list[dict]):
    """批量写入关键指标（先删后插）"""
    with get_session() as s:
        s.query(KeyIndicator).filter(KeyIndicator.project_id == project_id).delete()
        objs = [
            KeyIndicator(
                project_id=project_id,
                name=ind["name"],
                value=ind.get("value"),
                unit=ind.get("unit", ""),
                year=ind.get("year"),
                period_label=ind.get("period_label", ""),
                category=ind.get("category", ""),
            )
            for ind in indicators
        ]
        s.bulk_save_objects(objs)
        s.commit()


def get_indicators(project_id: int, category: str = None) -> list[KeyIndicator]:
    with get_session() as s:
        q = s.query(KeyIndicator).filter(KeyIndicator.project_id == project_id)
        if category:
            q = q.filter(KeyIndicator.category == category)
        return q.order_by(KeyIndicator.name, KeyIndicator.year).all()
