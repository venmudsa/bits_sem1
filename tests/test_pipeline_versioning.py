import unittest

from policydesk.pipeline import PolicyDesk


class VersionRankingTests(unittest.TestCase):
    def test_hyphenated_2021_list_pairs_with_current_2026_calendar(self):
        desk = object.__new__(PolicyDesk)

        self.assertTrue(desk.is_current("Holiday_Calendar_2026.pdf"))
        self.assertTrue(desk.is_superseded("holiday-list-2021.html"))
        self.assertTrue(
            desk.has_version_pair(
                ["holiday-list-2021.html", "holiday_calendar_2026.pdf"]
            )
        )


if __name__ == "__main__":
    unittest.main()
