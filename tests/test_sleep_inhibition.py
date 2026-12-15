import threading
import unittest

from physalix.sleep_inhibition import ES_CONTINUOUS, ES_SYSTEM_REQUIRED, SleepInhibitor


class SleepInhibitorTests(unittest.TestCase):
    def test_acquire_and_release_are_idempotent(self):
        calls = []
        inhibitor = SleepInhibitor(lambda flags: calls.append(flags) or 1)

        self.assertTrue(inhibitor.acquire())
        self.assertTrue(inhibitor.acquire())
        self.assertTrue(inhibitor.release())
        self.assertTrue(inhibitor.release())

        self.assertEqual(calls, [ES_CONTINUOUS | ES_SYSTEM_REQUIRED, ES_CONTINUOUS])
        self.assertFalse(inhibitor.active)

    def test_failed_api_does_not_report_active(self):
        inhibitor = SleepInhibitor(lambda flags: 0)

        self.assertFalse(inhibitor.acquire())

        self.assertFalse(inhibitor.active)
        self.assertIn("échoué", inhibitor.error)

    def test_release_requires_owner_thread(self):
        inhibitor = SleepInhibitor(lambda flags: 1)
        self.assertTrue(inhibitor.acquire())
        result = []
        thread = threading.Thread(target=lambda: result.append(inhibitor.release()))
        thread.start()
        thread.join()

        self.assertEqual(result, [False])
        self.assertTrue(inhibitor.active)
        self.assertTrue(inhibitor.release())
