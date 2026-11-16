import unittest
from src.run_pipeline import summarize, missing

class TestAudit(unittest.TestCase):
    def test_missing(self):
        self.assertTrue(missing('   '))
        self.assertTrue(missing(None))
        self.assertFalse(missing(0))
    def test_counts(self):
        comp, dup, n = summarize([('a', 'x'), ('b', 'x'), ('c', None)], ['ll_uuid','parcelnumb'])
        self.assertEqual(n, 3)
        self.assertEqual(comp[1]['missing'], 1)
        self.assertEqual(dup[0]['repeated_ids'], 0)
        self.assertEqual(dup[1]['additional_duplicate_rows'], 1)

if __name__ == '__main__':
    unittest.main()
