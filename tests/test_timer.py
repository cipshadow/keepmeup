import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class FakeTimer:
    def __init__(self, callback, interval):
        self.callback = callback
        self.interval = interval
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


class FakeApp:
    def __init__(self, *args, **kwargs):
        pass


class FakeMenuItem:
    def __init__(self, title, callback=None):
        self.title = title
        self.callback = callback
        self.state = False


def load_app_module():
    fake_application = types.SimpleNamespace(setActivationPolicy_=lambda policy: None)
    fake_rumps = types.SimpleNamespace(
        App=FakeApp,
        MenuItem=FakeMenuItem,
        Timer=FakeTimer,
        notification=lambda *args: None,
        quit_application=lambda: None,
    )
    sys.modules["rumps"] = fake_rumps
    sys.modules["AppKit"] = types.SimpleNamespace(
        NSApplication=types.SimpleNamespace(sharedApplication=lambda: fake_application),
        NSApplicationActivationPolicyAccessory=1,
    )
    module_path = Path(__file__).parents[1] / "keepmeup_menu.py"
    spec = importlib.util.spec_from_file_location("keepmeup_menu_under_test", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TimerExpiryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app_module = load_app_module()

    def setUp(self):
        self.app = self.app_module.KeepMeUp.__new__(self.app_module.KeepMeUp)
        self.events = []
        self.app.stop_all = lambda: self.events.append("off")
        self.app.start_device_awake = lambda: self.events.append("screen-off")
        self.app._lock_mac = lambda: self.events.append("lock")

    def test_lock_expiry_disables_keepmeup_before_locking(self):
        self.app._apply_timer_expiry(self.app_module.TIMER_ACTION_LOCK)

        self.assertEqual(self.events, ["off", "lock"])

    def test_screen_off_expiry_replaces_the_current_mode(self):
        self.app._apply_timer_expiry(self.app_module.TIMER_ACTION_SCREEN_OFF)

        self.assertEqual(self.events, ["off", "screen-off"])

    def test_off_expiry_disables_keepmeup(self):
        self.app._apply_timer_expiry(self.app_module.TIMER_ACTION_OFF)

        self.assertEqual(self.events, ["off"])

    def test_power_actions_can_be_selected_and_run_only_at_expiry(self):
        for label, event_id in [("Shut Down Mac", b"shut"), ("Sleep Mac", b"slep")]:
            with self.subTest(action=label):
                self.events.clear()
                self.check_timer_power_action(label, event_id)

    def check_timer_power_action(self, label, event_id):
        def choose(title, prompt, choices):
            if title == "KeepMeUp timer":
                return self.app_module.MODE_SCREEN_AWAKE
            self.assertEqual(
                [label for label, _ in choices],
                ["Turn KeepMeUp off", "Awake - screen off", "Lock Mac",
                 "Shut Down Mac", "Sleep Mac"],
            )
            return dict(choices)[label]

        self.app._choose_from_list = choose
        self.app._ask_timer_minutes = lambda: 5
        self.app.start_screen_awake = lambda: True
        self.app._request_mac_power_action = lambda event, _: self.events.append(event)
        self.app.cancel_timer_item = FakeMenuItem("Cancel timer")
        self.app.mode_timer = None

        with patch.object(self.app_module, "log"):
            self.app.configure_timer(None)
            timer = self.app.mode_timer
            self.assertTrue(timer.started)
            self.assertEqual(timer.interval, 300)
            self.assertEqual(self.events, ["off"])

            timer.callback(timer)

        self.assertTrue(timer.stopped)
        self.assertIsNone(self.app.mode_timer)
        self.assertEqual(self.events, ["off", "off", event_id])

    def test_timer_is_not_scheduled_when_its_mode_cannot_start(self):
        choices = iter([
            self.app_module.MODE_SCREEN_AWAKE,
            self.app_module.TIMER_ACTION_OFF,
        ])
        self.app._choose_from_list = lambda *args: next(choices)
        self.app._ask_timer_minutes = lambda: 5
        self.app._cancel_timer = lambda notification_body=None: False
        self.app.stop_all = lambda: None
        self.app.start_screen_awake = lambda: False
        self.app.cancel_timer_item = FakeMenuItem("Cancel timer")
        self.app.mode_timer = None

        self.app.configure_timer(None)

        self.assertIsNone(self.app.mode_timer)


class DisplayIdleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app_module = load_app_module()

    def setUp(self):
        self.app = self.app_module.KeepMeUp.__new__(self.app_module.KeepMeUp)
        self.app.mode = self.app_module.MODE_DEVICE_AWAKE
        self.app.screen_forced_off = False
        self.query = ["/usr/bin/pmset", "-g", "assertions"]
        self.force_off = ["pmset", "displaysleepnow"]

    def test_video_defers_screen_off_until_the_display_assertion_is_released(self):
        playing = types.SimpleNamespace(stdout=(
            "Assertion status system-wide:\n"
            "   PreventUserIdleDisplaySleep    1\n"
            "   PreventUserIdleSystemSleep     1\n"
            "Listed by owning process:\n"
            '   pid 710(VLC): NoDisplaySleepAssertion named: "VLC media playback"\n'
        ))
        paused = types.SimpleNamespace(stdout=(
            "Assertion status system-wide:\n"
            "   PreventUserIdleDisplaySleep    0\n"
            "   PreventUserIdleSystemSleep     1\n"
        ))
        with (
            patch.object(self.app_module, "get_idle_seconds", return_value=65),
            patch.object(self.app_module, "log"),
            patch.object(self.app_module.subprocess, "run", side_effect=[playing, paused, None]) as run,
        ):
            self.app._poll_idle(None)
            self.assertFalse(self.app.screen_forced_off)
            self.app._poll_idle(None)
            self.assertTrue(self.app.screen_forced_off)

        self.assertEqual(
            [call.args[0] for call in run.call_args_list],
            [self.query, self.query, self.force_off],
        )

    def test_unavailable_assertion_status_does_not_force_screen_off(self):
        with (
            patch.object(self.app_module, "get_idle_seconds", return_value=65),
            patch.object(self.app_module, "log"),
            patch.object(self.app_module.subprocess, "run", side_effect=OSError) as run,
        ):
            self.app._poll_idle(None)

        self.assertFalse(self.app.screen_forced_off)
        self.assertEqual(run.call_args.args[0], self.query)
        self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()
