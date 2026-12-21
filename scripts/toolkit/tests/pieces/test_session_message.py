"""The shared strict reader of a message from another session (global/scripts/lib/session_message.py): every real form
gives back exactly the sender's text, and no near miss does. The pause brake and the fallback gate read prompts through
it; their own tests feed hooks with the same table (message_frames).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_session_message -v
"""
import unittest

from scripts.toolkit.tests.pieces import message_frames as MF

import session_message as SM  # noqa: E402  (message_frames puts the lib folder on the path)

TEXT = '[cambio de cuenta] Texto de ejemplo.\n\nCon dos párrafos.'


class SessionMessageReader(unittest.TestCase):
    def test_every_real_form_gives_back_exactly_the_senders_text(self):
        for label, prompt in MF.real_forms(TEXT).items():
            with self.subTest(label):
                self.assertEqual(SM.unframed(prompt), TEXT)

    def test_no_near_miss_gives_back_the_text(self):
        self.assertEqual(SM.unframed(MF.bare(TEXT)), TEXT)
        for label, prompt in MF.forgeries(TEXT).items():
            with self.subTest(label):
                self.assertNotEqual(SM.unframed(prompt), TEXT)

    def test_a_prompt_that_is_not_a_message_comes_back_as_it_is_and_one_that_opens_like_it_does_not(self):
        self.assertEqual(SM.unframed('  hola  '), 'hola')
        self.assertIsNone(SM.unframed('<cross-session-message from="x">sin salto de línea</cross-session-message>'))
        self.assertTrue(SM.opens_like_message(MF.bare('x')) and SM.opens_like_message(MF.framed('x')))
        self.assertFalse(SM.opens_like_message('hola'))


if __name__ == '__main__':
    unittest.main()
