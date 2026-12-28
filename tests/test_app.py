from datetime import date
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app/streamlit_app.py"


def test_dashboard_defaults_match_summary():
    app = AppTest.from_file(str(APP_PATH), default_timeout=120)
    app.run()
    assert not app.exception
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics == {
        "商品销售额": "£8,351,999",
        "订单数": "18,283",
        "活跃客户数": "4,324",
        "客单价": "£456.82",
    }
    assert [tab.label for tab in app.tabs] == ["经营总览", "RFM 分层", "客户档案", "订单明细"]


def test_date_country_and_granularity_filters_do_not_break():
    app = AppTest.from_file(str(APP_PATH), default_timeout=120)
    app.run()
    app.date_input[0].set_value((date(2011, 1, 1), date(2011, 6, 30))).run()
    assert not app.exception
    assert app.metric[0].value == "£3,218,263"
    assert app.metric[2].value == "2,717"
    app.selectbox[0].set_value("France").run()
    assert not app.exception
    assert app.metric[0].value == "£71,505"
    app.radio[0].set_value("按日").run()
    assert not app.exception
    assert app.metric[0].value == "£71,505"
