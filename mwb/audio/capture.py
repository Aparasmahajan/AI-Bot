"""Microphone capture with PyAudioWPatch (design §16.1, proven by P0-1). The mic is open only while you dictate,
so Windows' "microphone in use" mark shows exactly when MWB listens. Audio stays in memory and is never saved.

Windows shares the mic at its own rate and channel count (48 kHz and 4 channels on this laptop); the core keeps one
channel and leaves the conversion to 16 kHz to the speech worker, which has numpy.

On Linux, PipeWire's pw-record is started for as long as the mic is open (so the desktop's "mic in use" mark is just
as honest) and sends 48 kHz mono on a pipe: it writes in 4 KB blocks, which at 48 kHz is every 43 ms, close to
Windows' 32 ms packets. PwSource(monitor=True) records what the speakers play instead, for a call's "them" lane."""
import io, os, shutil, subprocess, sys, threading, time, wave
from array import array

if sys.platform == 'win32':
    import pyaudiowpatch as pyaudio

PACKET_S = 0.032
PW_RATE = 48000


class PwSource:
    """PipeWire through pw-record: the default mic, or (monitor=True) what the default speakers play. start(callback)
    runs callback(samples: array('h'), mono) on a reader thread, like the other sources."""

    def __init__(self, monitor=False, rate=PW_RATE):
        self.monitor, self.rate = monitor, rate
        self.proc, self.thread = None, None
        self.device_name = 'speakers (PipeWire)' if monitor else 'default mic (PipeWire)'

    def rate_of(self):
        return self.rate

    def start(self, callback):
        exe = shutil.which('pw-record')
        if not exe:
            raise OSError('pw-record (PipeWire) is not installed')
        props = '{ application.name = "MWB" node.name = "mwb-%s" %s}' % (
            'speakers' if self.monitor else 'mic', 'stream.capture.sink = true ' if self.monitor else '')
        self.proc = proc = subprocess.Popen([exe, '--raw', '--rate', str(self.rate), '--channels', '1', '--format',
                                             's16', '-P', props, '-'], stdin=subprocess.DEVNULL,
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        from mwb import osapi
        osapi.end_with_me(proc)

        def run():
            fd, rest = proc.stdout.fileno(), b''
            while True:
                try:
                    data = os.read(fd, 65536)
                except OSError:
                    break
                if not data:
                    break
                data, rest = rest + data, b''
                if len(data) % 2:
                    data, rest = data[:-1], data[-1:]
                if data:
                    callback(array('h', data))

        self.thread = threading.Thread(target=run, daemon=True, name='pw-record')
        self.thread.start()
        return self.rate

    def stop(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(2)
            except subprocess.TimeoutExpired:
                p.kill()
        if self.thread:
            self.thread.join(1)
            self.thread = None

    def close(self):
        self.stop()


class Mic:
    """start(callback) opens the default mic; callback(samples: array('h'), mono) runs on PortAudio's thread."""

    def __init__(self):
        self._pa = None
        self._stream = None
        self.rate = 0
        self.device_name = ''

    def start(self, callback):
        if self._pa is None:
            self._pa = pyaudio.PyAudio()
        wasapi = self._pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        dev = self._pa.get_device_info_by_index(wasapi['defaultInputDevice'])   # follows a headset plugged in later
        self.rate, channels = int(dev['defaultSampleRate']), max(1, dev['maxInputChannels'])
        self.device_name = dev['name']

        def on_audio(data, frame_count, time_info, status):
            samples = array('h', data)
            callback(samples[0::channels] if channels > 1 else samples)
            return None, pyaudio.paContinue

        self._stream = self._pa.open(format=pyaudio.paInt16, channels=channels, rate=self.rate, input=True,
                                     input_device_index=dev['index'], frames_per_buffer=int(self.rate * PACKET_S),
                                     stream_callback=on_audio)
        return self.rate

    def stop(self):
        s, self._stream = self._stream, None
        if s:
            try:
                s.stop_stream()
                s.close()
            except OSError:
                pass

    def close(self):
        self.stop()
        if self._pa:
            self._pa.terminate()
            self._pa = None


class FileSource:
    """Plays a WAV file into the same callback, at real-time pace or faster: for tests without a microphone."""

    def __init__(self, path, speed=1.0, then_silence_s=0.0):
        self.path, self.speed, self.then_silence_s = path, speed, then_silence_s
        self._stop = threading.Event()
        self.rate = 0
        self.device_name = f'file {path}'
        self.done = threading.Event()

    def rate_of(self):
        with wave.open(str(self.path)) as w:
            return w.getframerate()

    def start(self, callback):
        with wave.open(str(self.path)) as w:
            self.rate, ch = w.getframerate(), w.getnchannels()
            data = array('h', w.readframes(w.getnframes()))
        mono = data[0::ch] if ch > 1 else data
        mono.extend([0] * int(self.rate * self.then_silence_s))
        step = int(self.rate * PACKET_S)

        def run():
            t0 = time.perf_counter()
            for i in range(0, len(mono), step):
                if self._stop.is_set():
                    break
                callback(mono[i:i + step])
                if self.speed:
                    delay = t0 + (i + step) / self.rate / self.speed - time.perf_counter()
                    if delay > 0:
                        time.sleep(delay)
            self.done.set()

        self._stop.clear()
        threading.Thread(target=run, daemon=True, name='file-source').start()
        return self.rate

    def stop(self):
        self._stop.set()

    def close(self):
        self.stop()


if sys.platform != 'win32':
    class Mic(PwSource):                    # noqa: F811 - the default mic, through PipeWire
        def __init__(self):
            super().__init__(monitor=False)


def wav_bytes(samples, rate):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return buf.getvalue()
