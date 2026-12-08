# Unit tests for the WAIT log parsing and resampling in wait_analysis.py

import unittest, tempfile
from pathlib import Path
import numpy as np
from wait_analysis import parse, stream


class TestWait(unittest.TestCase):

    def test_pose(self):
        # Head/hand line: time is the 2nd field; position and rotation are flattened
        t, v, _ = parse('100,2.5,(1, 2, 3),(359, 0, 1)', 'head')
        self.assertEqual(t, 2.5)
        np.testing.assert_array_equal(v, [1, 2, 3, 359, 0, 1])

    def test_gaze_parentheses(self):
        # Gaze object names can contain parentheses themselves, like "Door (21)"
        t, v, obj = parse('100,2.5,Door (21),(-1, 2, 3)', 'gaze')
        self.assertEqual(obj, 'Door (21)')
        np.testing.assert_array_equal(v, [-1, 2, 3])

    def test_resample_wrap(self):
        # 22 lines at 10 Hz whose first rotation angle goes 359, 0, 1, 2, ...
        # After unwrapping it should rise smoothly: +19 degrees across the
        # 20 resampled points (2 seconds at 10 Hz)
        with tempfile.TemporaryDirectory() as d:
            lines = ['header']
            for i in range(22):
                seconds = i / 10              # 0.0, 0.1, 0.2, ...
                angle = (359 + i) % 360       # 359, 0, 1, 2, ...
                lines.append(f'{i},{seconds},(0,0,0),({angle},0,0)')

            p = Path(d) / 'x.csv'
            p.write_text('\n'.join(lines) + '\n')

            a, _, _ = stream(p, 'head', 2, 10)
            self.assertEqual(a.shape, (20, 6))
            self.assertAlmostEqual(a[-1, 3] - a[0, 3], 19)


if __name__ == '__main__':
    unittest.main()