import unittest

from policydesk.scoring import fact_present


class FactAlternativeTests(unittest.TestCase):
    def test_pipe_separated_values_are_alternatives(self):
        self.assertTrue(fact_present("three months|3 months", "Within three months"))
        self.assertTrue(fact_present("2|two", "More than 2 consecutive days"))
        self.assertFalse(fact_present("three months|3 months", "Within 30 days"))


if __name__ == "__main__":
    unittest.main()
