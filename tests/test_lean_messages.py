import pytest

VIEW_ONLY_KEYS = ["reclaim_button", "share_button", "reclaim_apply", "reclaim_delete_confirm_title",
                  "reclaim_delete_yes", "reclaim_delete_no", "share_save", "share_pick_title", "share_filter"]


@pytest.mark.parametrize("key", VIEW_ONLY_KEYS)
def test_every_string_only_the_qt_views_read_exists_and_is_not_empty(key):
    from app.messages import MESSAGES
    assert isinstance(MESSAGES[key], str) and MESSAGES[key].strip()


def test_the_zip_filter_name_leaves_the_pattern_to_the_view():
    from app.messages import MESSAGES
    assert "*" not in MESSAGES["share_filter"]
