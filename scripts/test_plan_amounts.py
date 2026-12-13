from unittest import TestCase
from plan_amounts import extract


class PlanAmountTests(TestCase):
    def test_large_scale_multiplies_its_entire_coefficient(self):
        for raw, amount in (("4천 320만 원", 43200000), ("3억 6천7백52만 9천원", 367529000),
                            ("1조 8억 7만원", 1000800070000), ("35만 2천원", 352000)):
            with self.subTest(raw=raw):
                self.assertEqual([m.value for m in extract(raw)], [amount])

    def test_overlapping_or_partial_group_is_not_a_smaller_budget(self):
        for raw in ("1억 8천", "7천 2천원", "1억 2억원", "1만 50000원"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                extract(raw)
