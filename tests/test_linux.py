"""The Linux port: settings paths, PipeWire's mic streams, call detection, the Trash, the watchdog's clean-up guard,
the keyring and the X key codes. Nothing here presses a key, opens the mic or touches your clipboard."""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

if sys.platform == 'win32':
    raise unittest.SkipTest('Linux only')

from mwb import config, linuxapi, watchdog                                    # noqa: E402
from mwb.sensors import meeting_detector as md                                # noqa: E402


def node(binary, kind='Stream/Input/Audio', state='running', pid=100, **props):
    p = {'media.class': kind, 'application.process.binary': binary, 'application.process.id': str(pid), **props}
    return {'type': 'PipeWire:Interface:Node', 'info': {'state': state, 'props': p}}


class Settings(unittest.TestCase):
    def test_linux_overlay_and_places(self):
        cfg = config.load()
        self.assertEqual(cfg['meetings']['outlook'], 'off')
        self.assertTrue(cfg['speech']['python'].startswith('~'))
        self.assertTrue(str(config.LOCAL).endswith('MWB'))
        if not os.environ.get('XDG_CONFIG_HOME'):
            self.assertIn('.config', str(config.APPDATA))

    def test_windows_variables_map_to_linux_places(self):
        home = str(Path.home())
        self.assertEqual(str(config.path('%USERPROFILE%\\Tools\\llamacpp')), f'{home}/Tools/llamacpp')
        self.assertEqual(config.path('%LOCALAPPDATA%\\MWB\\models'), config.LOCAL / 'models')
        self.assertEqual(str(config.path('~/x')), f'{home}/x')


class PipeWire(unittest.TestCase):
    def test_only_running_mic_streams_of_other_programs(self):
        dump = [node('brave', pid=10), node('zoom', kind='Stream/Output/Audio', pid=11),
                node('slack', state='idle', pid=12), node('python3', pid=13, **{'application.name': 'MWB'}),
                node('obs', pid=14, **{'stream.capture.sink': 'true'}), node('', pid=15), node('teams', pid=99),
                {'type': 'PipeWire:Interface:Port', 'info': {}}]
        self.assertEqual(md.pipewire_mic_streams(dump, me=99), [('brave', 10)])

    def test_first_seen_time_is_kept_while_the_mic_is_held(self):
        md._first_seen.clear()
        a = md.linux_holders(streams=[('zoom', 1)], now=100.0)
        b = md.linux_holders(streams=[('zoom', 1)], now=130.0)
        self.assertEqual((a[0].since, b[0].since), (100.0, 100.0))
        self.assertEqual(md.linux_holders(streams=[], now=140.0), [])
        self.assertEqual(md.linux_holders(streams=[('zoom', 1)], now=150.0)[0].since, 150.0)
        self.assertEqual(md.linux_holders('webcam', streams=[('zoom', 1)]), [])

    def test_a_meet_tab_in_brave_becomes_a_call_after_20_s(self):
        md._first_seen.clear()
        det = md.Detector(md.Apps(), own=md.own_keys(),
                          read=lambda dev: md.linux_holders(dev, [('brave', 5)], now=1000.0),
                          titles=lambda names: ['Meet - abc-defg-hij - Brave'])
        self.assertEqual(det.poll(now=1005.0), [])
        (kind, call), = det.poll(now=1021.0)
        self.assertEqual((kind, call.name, call.policy, call.title), ('start', 'Google Meet in Brave', 'record',
                                                                      'abc-defg-hij'))


class Trash(unittest.TestCase):
    def test_by_hand_when_gio_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'journal.md'
            f.write_text('x')
            with mock.patch.dict(os.environ, {'XDG_DATA_HOME': str(Path(d) / 'data')}), \
                    mock.patch.object(linuxapi.shutil, 'which', return_value=None):
                self.assertTrue(linuxapi.recycle(f))
            self.assertFalse(f.exists())
            self.assertTrue((Path(d) / 'data' / 'Trash' / 'files' / 'journal.md').exists())
            info = (Path(d) / 'data' / 'Trash' / 'info' / 'journal.md.trashinfo').read_text()
            self.assertIn('Path=', info)
            self.assertIn('DeletionDate=', info)


class Watchdog(unittest.TestCase):
    def test_never_ends_its_own_group_or_a_bad_pid(self):
        with mock.patch.object(watchdog.os, 'killpg') as kill:
            for pid in (0, -1, None, os.getpgrp()):
                watchdog.end_leftovers(pid)
            kill.assert_not_called()


class Memory(unittest.TestCase):
    def test_free_and_own_memory(self):
        self.assertGreater(linuxapi.free_gb(), 0)
        self.assertLessEqual(linuxapi.free_gb(), linuxapi.total_gb())
        rss, private = linuxapi.process_mb()
        self.assertGreater(rss, 0)


@unittest.skipUnless(os.environ.get('DISPLAY') and linuxapi.x11, 'needs an X11 session')
class Keys(unittest.TestCase):
    def test_every_key_mwb_reads_has_a_keycode(self):
        from mwb import hotkeys
        for vk in (linuxapi.VK_CONTROL, linuxapi.VK_MENU, linuxapi.VK_SHIFT, linuxapi.VK_CAPITAL,
                   linuxapi.VK_SPACE, linuxapi.VK_ESCAPE, linuxapi.VK_V, ord('P'), ord('J')):
            self.assertTrue(linuxapi.keycodes(vk), hex(vk))
        mods, vk, held = hotkeys.parse('ctrl+alt+space')
        self.assertTrue(all(linuxapi.keycodes(v) for v in held))

    def test_terminals_paste_with_shift(self):
        with mock.patch.object(linuxapi, 'send_keys') as send:
            linuxapi.send_paste('xfce4-terminal')
            linuxapi.send_paste('code')
        shifted, plain = (c.args for c in send.call_args_list)
        self.assertIn((linuxapi.VK_SHIFT, False), shifted)
        self.assertNotIn((linuxapi.VK_SHIFT, False), plain)


class Keyring(unittest.TestCase):
    TARGET = 'MWB/selftest/test_linux'

    def test_round_trip_with_a_fake_secret(self):
        from mwb import credentials
        try:
            credentials.read(self.TARGET)
        except OSError as e:
            self.skipTest(f'no keyring: {e}')
        self.addCleanup(credentials.delete, self.TARGET)
        credentials.write(self.TARGET, 'not-a-real-key', comment='MWB self-test (fake)')
        self.assertEqual(credentials.read(self.TARGET).secret, 'not-a-real-key')
        self.assertTrue(credentials.delete(self.TARGET))
        self.assertIsNone(credentials.read(self.TARGET))


if __name__ == '__main__':
    unittest.main()
