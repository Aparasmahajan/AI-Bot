"""The desktop keyring through the freedesktop.org Secret Service over D-Bus (GNOME Keyring here), with GIO from the
system's PyGObject: no extra library. The secret travels over your own session bus only, and the keyring keeps it
encrypted with your login password. Items carry the attribute mwb-target = "MWB/api-key/<provider>"."""
import datetime

from mwb.credentials import Stored

NAME, PATH = 'org.freedesktop.secrets', '/org/freedesktop/secrets'
SERVICE, COLLECTION, ITEM, PROMPT = ('org.freedesktop.Secret.Service', 'org.freedesktop.Secret.Collection',
                                     'org.freedesktop.Secret.Item', 'org.freedesktop.Secret.Prompt')
SCHEMA = 'io.github.mwb.Secret'
TIMEOUT_MS = 10000


def _gi():
    try:
        from gi.repository import Gio, GLib
    except ImportError as e:
        raise OSError('PyGObject (python3-gi) is needed to reach the keyring') from e
    return Gio, GLib


class _Keyring:
    def __init__(self):
        self.Gio, self.GLib = _gi()
        try:
            self.bus = self.Gio.bus_get_sync(self.Gio.BusType.SESSION, None)
            self.session = self._call(PATH, SERVICE, 'OpenSession', ('sv', 'plain', self.GLib.Variant('s', '')),
                                      '(vo)')[1]
        except self.GLib.Error as e:
            raise OSError(f'the keyring could not be reached: {e.message}') from e

    def _call(self, path, iface, method, args=None, reply=None):
        V = self.GLib.Variant
        params = V(f'({args[0]})', args[1:]) if args else None
        r = self.bus.call_sync(NAME, path, iface, method, params, self.GLib.VariantType(reply) if reply else None,
                               self.Gio.DBusCallFlags.NONE, TIMEOUT_MS, None)
        return r.unpack() if r is not None else ()

    def _prompt(self, prompt):
        """Show the keyring's own prompt (to unlock it, say) and wait for you. False if you dismissed it."""
        if prompt == '/':
            return True
        loop, out = self.GLib.MainLoop(), {'ok': False}

        def done(conn, sender, path, iface, signal, params):
            out['ok'] = not params.unpack()[0]
            loop.quit()
        sub = self.bus.signal_subscribe(NAME, PROMPT, 'Completed', prompt, None, self.Gio.DBusSignalFlags.NONE, done)
        try:
            self._call(prompt, PROMPT, 'Prompt', ('s', ''))
            self.GLib.timeout_add_seconds(120, loop.quit)
            loop.run()
        finally:
            self.bus.signal_unsubscribe(sub)
        return out['ok']

    def _unlock(self, paths):
        unlocked, prompt = self._call(PATH, SERVICE, 'Unlock', ('ao', list(paths)), '(aoo)')
        if prompt != '/' and not self._prompt(prompt):
            raise OSError('the keyring stayed locked')

    def find(self, target):
        unlocked, locked = self._call(PATH, SERVICE, 'SearchItems', ('a{ss}', {'mwb-target': target}), '(aoao)')
        if locked:
            self._unlock(locked)
        return list(unlocked) + list(locked)

    def secret(self, item):
        s = self._call(item, ITEM, 'GetSecret', ('o', self.session), '((oayays))')[0]
        return bytes(s[2])

    def modified(self, item):
        v = self._call(item, 'org.freedesktop.DBus.Properties', 'Get', ('ss', ITEM, 'Modified'), '(v)')[0]
        return datetime.datetime.fromtimestamp(v) if v else datetime.datetime.now()

    def store(self, target, secret, user, comment):
        V = self.GLib.Variant
        collection = self._call(PATH, SERVICE, 'ReadAlias', ('s', 'default'), '(o)')[0]
        if collection == '/':
            raise OSError('the keyring has no default collection (open "Passwords and Keys" once to create it)')
        self._unlock([collection])
        attrs = {'mwb-target': target, 'xdg:schema': SCHEMA}
        if user:
            attrs['user'] = user
        props = {f'{ITEM}.Label': V('s', comment or target), f'{ITEM}.Attributes': V('a{ss}', attrs)}
        value = (self.session, b'', secret.encode('utf-8'), 'text/plain; charset=utf8')
        item, prompt = self._call(collection, COLLECTION, 'CreateItem', ('a{sv}(oayays)b', props, value, True),
                                  '(oo)')
        if prompt != '/' and not self._prompt(prompt):
            raise OSError('the keyring did not save the key')

    def remove(self, item):
        prompt = self._call(item, ITEM, 'Delete', None, '(o)')[0]
        if prompt != '/' and not self._prompt(prompt):
            raise OSError('the keyring did not remove the key')


def _keyring():
    k = _Keyring()
    return k, k.GLib.Error


def read(target):
    """The stored secret and when it was saved, or None if there is none."""
    k, err = _keyring()
    try:
        items = k.find(target)
        if not items:
            return None
        return Stored(k.secret(items[0]).decode('utf-8'), k.modified(items[0]))
    except err as e:
        raise OSError(f'the keyring could not be read: {e.message}') from e


def write(target, secret, user='', comment=''):
    """Create or replace the secret."""
    k, err = _keyring()
    try:
        k.store(target, secret, user, comment)
    except err as e:
        raise OSError(f'the keyring could not save the key: {e.message}') from e


def delete(target):
    """Remove the secret. Returns False if there was none."""
    k, err = _keyring()
    try:
        items = k.find(target)
        for item in items:
            k.remove(item)
        return bool(items)
    except err as e:
        raise OSError(f'the keyring could not remove the key: {e.message}') from e
