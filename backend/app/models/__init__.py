"""各应用只声明实际使用的模型。Alembic 不直接使用全局 Base.metadata。"""

from sqlalchemy import MetaData, Table

from app.models.user import User
from libs.database.base import Base


def core_tables() -> tuple[Table, ...]:
    """显式选择核心表，不随示例和可选模型的导入顺序变化。"""
    return (Base.metadata.tables[User.__tablename__],)


def core_metadata() -> MetaData:
    metadata = MetaData()
    for table in core_tables():
        table.to_metadata(metadata)
    return metadata
