from config.data_download_config import DAILY_UPDATE_DATA_TYPES
from share.types import DataType


def test_d_stage_sector_moneyflow_types_are_in_daily_update_types() -> None:
    assert DataType.MONEYFLOW_IND_THS in DAILY_UPDATE_DATA_TYPES
    assert DataType.MONEYFLOW_CNT_THS in DAILY_UPDATE_DATA_TYPES
