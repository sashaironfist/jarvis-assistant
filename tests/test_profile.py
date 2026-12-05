"""Learning how you speak: accuracy scores, mishearings and fixes."""

import unittest
from unittest import mock

from jarvis.profile import VoiceProfile, mishearings, word_accuracy


class Accuracy(unittest.TestCase):
    def test_scores(self):
        self.assertEqual(word_accuracy("open Spotify", "open spotify"), 1.0)
        self.assertEqual(word_accuracy("set a timer for 5 minutes", "set a timer for five minutes"), 1.0)
        self.assertEqual(word_accuracy("open Spotify", "open spot if eye"), 0.5)
        self.assertEqual(word_accuracy("", "anything"), 1.0)
        self.assertEqual(word_accuracy("open Spotify", ""), 0.0)

    def test_mishearings_keep_your_spelling(self):
        self.assertEqual(mishearings("open qBittorrent", "open cue bit torrent"), [("cue bit torrent", "qBittorrent")])
        self.assertEqual(mishearings("open Spotify", "open spotify"), [])


class Fixes(unittest.TestCase):
    def test_apply(self):
        p = VoiceProfile(corrections={"cue bit torrent": "qBittorrent", "jar vis": "Jarvis", "vis": "VIS", "cat": "Kat"})
        self.assertEqual(p.apply("Open Cue Bit Torrent"), "Open qBittorrent")
        self.assertEqual(p.apply("hey jar vis"), "hey Jarvis", "longest fix first, then whole words only")
        self.assertEqual(p.apply("concatenate the cat"), "concatenate the Kat")

    def test_learn(self):
        p = VoiceProfile()
        fixes, words = p.learn("open cue bit torrent", "open qBittorrent", save=False)
        self.assertEqual(fixes, [("cue bit torrent", "qBittorrent")])
        self.assertEqual(words, ["qBittorrent"])
        self.assertEqual(p.apply("open cue bit torrent"), "open qBittorrent")
        self.assertEqual(p.learn("open cue bit torrent", "open qBittorrent", save=False), ([], []), "already known")

    def test_everyday_word_swaps_are_not_learned(self):
        p = VoiceProfile()
        fixes, words = p.learn("play the song", "play a song", save=False)
        self.assertEqual((fixes, words), ([], []))
        self.assertEqual(p.corrections, {})

    def test_add_and_remove(self):
        p = VoiceProfile()
        with mock.patch.object(VoiceProfile, "save") as save:
            self.assertTrue(p.add_correction("Jar Vis", "Jarvis"))
            self.assertFalse(p.add_correction("jarvis", "Jarvis"), "only a different capital letter")
            self.assertFalse(p.add_correction("", "Jarvis"))
            self.assertEqual(p.corrections, {"jar vis": "Jarvis"})
            p.remove_correction("JAR VIS")
            self.assertEqual(p.corrections, {})
        self.assertEqual(save.call_count, 2)


if __name__ == "__main__":
    unittest.main()
