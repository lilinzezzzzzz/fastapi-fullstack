from pathlib import Path
from typing import TYPE_CHECKING

from app.migration import migrate_application
from app.models import core_metadata

if TYPE_CHECKING:
    from app.config import Settings


def load(root: Path) -> Settings:
    from app.config import Settings, load_config

    return load_config(root, Settings)


migrate_application(core_metadata(), load)
