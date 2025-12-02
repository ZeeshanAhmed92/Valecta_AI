from utils.report_utils import load_json_report


def test_load_json_report_handles_code_fence():
    raw = """```json
    [
        {"Control Id": "4.1", "Policy": "Example"}
    ]
    ```"""

    result = load_json_report(raw)

    assert result == [{"Control Id": "4.1", "Policy": "Example"}]


def test_load_json_report_combines_multiple_arrays():
    raw = """
    [
        {"Control Id": "4.1"}
    ]
    [
        {"Control Id": "5.2"}
    ]
    """

    result = load_json_report(raw)

    assert result == [{"Control Id": "4.1"}, {"Control Id": "5.2"}]


def test_load_json_report_passthrough_when_dicts():
    payload = [{"Control Id": "6.1"}]

    assert load_json_report(payload) == payload

