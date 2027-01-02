"""Exercise the public merge gate on independent checkouts."""
from pathlib import Path
import tempfile
import unittest

from scripts.toolkit import behavior_check as gate, import_cycles


class ImportTests(unittest.TestCase):
    def compare(self, before, after):
        with tempfile.TemporaryDirectory() as home:
            def tree(name, files):
                root = Path(home, name)
                for path, text in files.items():
                    dest = root / import_cycles.ROOT / path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(text)
                return gate.Tree(root)
            return [f.text for f in gate.check(tree('head', after), tree('base', before), strict=True)
                    if f.behavior == 'SE-IMPORTS']

    def test_replacing_one_cycle_with_another_fails(self):
        old = {'a.py': 'from . import b', 'b.py': 'import supervisor.a'}
        new = {'a.py': 'from .nested import c', 'nested/c.py': 'def lookup():\n    from .. import a'}
        self.assertEqual(self.compare(old, old), [])
        self.assertEqual(len(self.compare(old, new)), 2)
        self.assertEqual(self.compare(new, {'a.py': 'from . import b', 'b.py': 'pass'}), [])

    def test_moving_existing_cycle_to_module_scope_fails(self):
        old = {'a.py': 'from . import b', 'b.py': 'def f():\n    from supervisor import a'}
        new = dict(old, **{'b.py': 'from .a import f'})
        found = self.compare(old, new)
        self.assertEqual(len(found), 2)
        self.assertTrue(all('top-level' in text for text in found))
        self.assertTrue(self.compare(old, {'b.py': 'import !'}))
