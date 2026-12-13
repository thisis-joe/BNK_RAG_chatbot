import unittest

from replay_ui import screen_groups


class ScreenGroupsTests(unittest.TestCase):
    def test_show_pre_reset_turns_in_the_original_bank_only(self):
        turns = [dict(question=str(n), action=action, bank=bank) for n, (action, bank) in enumerate(
            [("ask", "A"), ("switch", "B"), ("ask", "B"), ("new", "B"), ("ask", "B")], 1)]
        actual = {("example", i): {"response": dict(status="RESET" if i == 5 else "OK")} for i in range(1, 6)}
        groups = screen_groups([dict(id="example", screen=True, turns=turns)], actual)
        self.assertEqual([[r["historyId"] for r in rows] for _, _, rows in groups], [[1], [2, 3], [4], [5]])
        self.assertTrue(all(len({r["bank"] for r in rows}) == 1 for _, _, rows in groups))
