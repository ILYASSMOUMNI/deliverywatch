import pandas as pd
import pytest


@pytest.fixture
def train_frame():
    return pd.DataFrame([
        {"approval_weekday": i % 7, "days_to_promise": i + 1, "item_count": i % 3 + 1,
         "basket_value": 40 + i * 3, "freight_value": 9 + i, "customer_state": ["SP", "RJ"][i % 2],
         "late": i % 2}
        for i in range(20)
    ])
