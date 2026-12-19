from processing_fakes import snapshot
from session_tree import EXPECTED, build_sl1


def test_list_sessions_orders_newest_first_with_the_first_matching_status_and_skips_the_unusable(tmp_path):
    from core.session import list_sessions
    campaign = build_sl1(tmp_path / "Camp")
    before = snapshot(campaign)
    listing = sorted(campaign.glob("**/*"))

    found = list_sessions(campaign)

    assert [(path.name, status) for path, status in found] == EXPECTED
    assert all(path == campaign / "sessions" / path.name for path, _ in found)
    assert snapshot(campaign) == before
    assert sorted(campaign.glob("**/*")) == listing


def test_list_sessions_of_a_campaign_with_no_sessions_folder_is_empty_and_creates_nothing(tmp_path):
    from core.session import list_sessions
    campaign = tmp_path / "Camp"
    campaign.mkdir()
    assert list_sessions(campaign) == []
    assert list(campaign.iterdir()) == []
