from utils.security import sanitize_filename


def test_sanitize_filename_removes_dirs_and_invalid_chars():
    unsafe = "../weird/../../report?.pdf"

    result = sanitize_filename(unsafe, "policy")

    assert result == "policy_report_.pdf"

