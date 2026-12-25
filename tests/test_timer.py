import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class FakeTimer:
    def __init__(self, callback, interval):
        self._nstimer = self
        self.callback = callback
        self.interval = interval
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True
        self.callback(self)

    def stop(self):
        self.stopped = True


class FakeApp:
    def __init__(self, *args, **kwargs):
        pass


class FakeMenuItem:
    def add(self, item):
        pass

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
    loop = types.SimpleNamespace(addTimer_forMode_=lambda *args: None)
    sys.modules["Foundation"] = types.SimpleNamespace(
        NSRunLoop=types.SimpleNamespace(currentRunLoop=lambda: loop),
        NSRunLoopCommonModes="common",
    )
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

        with patch.object(self.app_module, "log"), patch.object(self.app_module.time, "monotonic", return_value=0) as clock:
            self.app.configure_timer(None)
            timer = self.app.mode_timer
            self.assertTrue(timer.started)
            self.assertEqual(self.app.timer_deadline, 300)
            self.assertEqual(self.events, ["off"])

            clock.return_value = 300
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


class TimerStateTests(unittest.TestCase):
    def setUp(self):
        m = self.m = load_app_module()
        for target, name in [(m, "log"), (m.subprocess, "Popen"), (m, "get_idle_seconds")]:
            mock = self.start_patch(target, name)
            if name == "get_idle_seconds":
                mock.return_value = 0
        self.run = self.start_patch(m.subprocess, "run")
        self.clock = self.start_patch(m.time, "monotonic", return_value=100)
        self.app = m.KeepMeUp()
        self.app._set_icon = lambda *args, **kwargs: None
        self.events = []
        self.app._lock_mac = lambda: self.events.append("lock")
        self.app._request_mac_power_action = lambda event, _: self.events.append(event)

    def start_patch(self, target, name, **kwargs):
        patcher = patch.object(target, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def start(self, mode, action):
        choices = iter([mode, action])
        self.app._choose_from_list = lambda *args: next(choices)
        self.app._ask_timer_minutes = lambda: 120
        self.app.configure_timer(None)
        return self.app.mode_timer

    def check_mode(self, mode):
        app = self.app
        self.assertEqual(app.mode, mode)
        self.assertEqual(app.idle_timer is not None, mode == "device_awake")
        self.assertEqual(app.process is not None, mode != "off")
        self.assertEqual([app.screen_awake_item.state, app.device_awake_item.state,
                          app.off_item.state], [mode == "screen_awake",
                                               mode == "device_awake", mode == "off"])

    def test_immediate_display_sleep_and_countdown(self):
        self.app.select_device_awake(None)
        self.run.assert_called_once_with(["pmset", "displaysleepnow"], check=True)
        self.check_mode("device_awake")
        timer = self.start("device_awake", "screen_off")
        self.assertEqual(self.run.call_count, 2)
        self.assertEqual(self.app.title, "2:00:00")
        self.clock.return_value += 3601.4
        timer.callback(timer)
        self.assertEqual(self.app.title, "59:59")
        self.clock.return_value += 3600
        timer.callback(timer)
        self.assertEqual(self.run.call_count, 3)
        self.assertEqual(self.app.title, "")
        self.check_mode("device_awake")

    def test_all_modes_and_actions(self):
        for mode in ("screen_awake", "device_awake"):
            for action in self.m.TIMER_ACTION_TITLES:
                with self.subTest(mode=mode, action=action):
                    self.events.clear()
                    timer = self.start(mode, action)
                    self.clock.return_value += 7199.99
                    timer.callback(timer)
                    self.check_mode(mode)
                    self.assertEqual(self.events, [])
                    self.clock.return_value += 0.02
                    timer.callback(timer)
                    timer.callback(timer)
                    self.check_mode("device_awake" if action == "screen_off" else "off")
                    self.assertTrue(timer.stopped)
                    self.assertEqual(self.events, {"sleep": [b"slep"], "shut_down": [b"shut"],
                                                   "lock": ["lock"]}.get(action, []))

    def test_manual_changes_cancel_and_stale_callbacks_are_ignored(self):
        for method, expected in [(self.app.select_off, "off"),
                                 (self.app.select_device_awake, "device_awake"),
                                 (self.app.select_screen_awake, "screen_awake"),
                                 (self.app.cancel_timer, "screen_awake")]:
            old = self.start("device_awake", "shut_down")
            current = self.start("screen_awake", "sleep")
            self.clock.return_value += 7201
            old.callback(old)
            self.assertIs(self.app.mode_timer, current)
            method(None)
            self.assertEqual(self.app.title, "")
            current.callback(current)
            self.check_mode(expected)
            self.assertEqual(self.events, [])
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
