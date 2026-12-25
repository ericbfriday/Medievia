import tempfile
import unittest
from pathlib import Path
from zone_maps import rooms

class ParserTest(unittest.TestCase):
    def parse(self, text):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'zone'; p.write_text(text,encoding='latin-1'); return rooms(p)
    def test_multiline_exit_and_sentinel(self):
        result=self.parse('#42\nRoom~\nLine one\nLine two~\n7 4 1 0\n0 0 0 0\n-1 0 0\nD4\n~\ndoor~\nleaves~\narrives~\n3 -1 99\nE\nsign~\nWords~\nS\n#42\n$~\n')
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['exits'][0]['to_room'],99)
        self.assertEqual(result[0]['exits'][0]['direction'],'up')
        self.assertEqual(result[0]['extra_descriptions'][0]['keyword'],'sign')
    def test_truncated_string(self):
        with self.assertRaises(ValueError): self.parse('#1\nNo terminator')
    def test_unknown_section(self):
        with self.assertRaises(ValueError): self.parse('#1\nRoom~\nDescription~\n0 0 0 0 0 0 0 0 0 0 0\nD6\n')

if __name__=='__main__': unittest.main()
