from app.services.selection_preference import (
    preference_sort_key,
    preference_tier,
    selection_withhold_reason,
)


def test_btts_no_is_withheld():
    assert selection_withhold_reason("btts", "no") == "btts_no_difficult"
    assert selection_withhold_reason("btts", "yes") is None
    assert selection_withhold_reason("1x2", "home") is None


def test_preference_ranks_wins_and_overs_above_unders_and_btts_no():
    favorite = "away"
    win = preference_tier("1x2", "away", favorite)
    corners_most = preference_tier("corners_most", "away", favorite)
    shots_over = preference_tier("shots_ou_22.5", "over", favorite)
    corners_over = preference_tier("corners_ou_9.5", "over", favorite)
    goals_over = preference_tier("goals_ou_2.5", "over", favorite)
    btts_yes = preference_tier("btts", "yes", favorite)
    goals_under = preference_tier("goals_ou_2.5", "under", favorite)
    btts_no = preference_tier("btts", "no", favorite)
    assert win > corners_most > shots_over > corners_over > goals_over > btts_yes
    assert btts_yes > goals_under > btts_no


def test_preference_sort_puts_the_win_ahead_of_a_higher_under():
    favorite = "home"
    picks = [
        ("goals_ou_3.5", "under", 0.88, 1.12),
        ("1x2", "home", 0.72, 1.35),
        ("btts", "no", 0.80, 1.40),
        ("corners_ou_9.5", "over", 0.74, 1.50),
    ]
    ranked = sorted(
        picks,
        key=lambda item: preference_sort_key(item[0], item[1], item[2], favorite, item[3]),
        reverse=True,
    )
    assert ranked[0][:2] == ("1x2", "home")
    assert ranked[1][:2] == ("corners_ou_9.5", "over")
    assert ranked[-1][:2] == ("btts", "no")
