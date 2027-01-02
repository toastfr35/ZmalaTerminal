"""One silent, self-closing rehearsal of the native screen alongside the kiosk."""

import json
import resource
import sys
import time
import tkinter as tk

from zmala_terminal.common.model import TerminalModel
from zmala_terminal.common.ui.scene import Scene
from zmala_terminal.experimental.astrid.linux_view import LinuxAssistant


class Preview:
    language = 'fr'
    font_family = 'DejaVu Sans'
    setup_stage = television = None
    settings_open = closed = False
    status_width = 0

    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title('Zmala · Astrid · Démonstration silencieuse')
        w, h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f'{w}x{h}+0+0')
        self.root.overrideredirect(True)
        self.ui_scale = h / 720
        self.connectivity = tk.Canvas(self.root)
        self.model = TerminalModel()
        self.scene = Scene(self)
        self.assistant = MeasuredView(self, 'silent')
        self.assistant.automatic = True
        self.error = False
        self.root.report_callback_exception = self.failed
        self.root.bind('<Escape>', lambda event: self.render())
        self.root.after(55000, self.timeout)
        self.root.after(100, self.poll)

    def failed(self, kind, value, tb):
        import traceback

        traceback.print_exception(kind, value, tb)
        self.error = True
        self.render()

    def timeout(self):
        self.error = True
        self.render()

    def render(self):
        self.closed = True
        self.root.quit()

    def poll(self):
        if self.assistant.start_failed:
            self.timeout()
        elif self.assistant.session and self.assistant.session.replay:
            self.assistant.report()
            self.root.after(900, self.render)
        else:
            self.root.after(100, self.poll)

    def run(self):
        try:
            self.assistant.enter()
            self.root.update_idletasks()
            self.root.deiconify()
            self.root.lift()
            self.root.mainloop()
        finally:
            self.assistant.close()
            self.root.destroy()
        return int(self.error)


class MeasuredView(LinuxAssistant):
    def __init__(self, *args):
        super().__init__(*args)
        self.times = []
        self.poses = set()
        self.levels = set()
        self.phases = set()
        self.gaze = set()
        self.changes = 0

    def animate(self, now, phase, jaw, **kwargs):
        if not self.times:
            self.start = time.process_time()
            print('Playing silent track', self.geometry, flush=True)
        self.times.append(time.monotonic())
        previous = self.last_pose
        super().animate(now, phase, jaw, **kwargs)
        self.changes += previous != self.last_pose
        self.poses.add(self.last_pose.head)
        self.gaze.add(self.last_pose.gaze)
        self.levels.add(jaw)
        self.phases.add(phase.name)

    def report(self):
        elapsed = self.times[-1] - self.times[0]
        gaps = sorted((b - a) * 1000 for a, b in zip(self.times, self.times[1:]))
        print(
            json.dumps(
                dict(
                    seconds=round(elapsed, 2),
                    size=self.geometry,
                    head_poses=len(self.poses),
                    jaw_levels=len(self.levels),
                    gaze=sorted(self.gaze),
                    states=sorted(self.phases),
                    changes=self.changes,
                    updates_per_second=round(len(gaps) / elapsed, 1),
                    p95_ms=round(gaps[int(len(gaps) * 0.95)], 1),
                    longest_ms=round(gaps[-1], 1),
                    cpu_one_core_pct=round(100 * (time.process_time() - self.start) / elapsed, 1),
                    peak_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
                    audio_modules=sorted(
                        set(sys.modules)
                        & {
                            'sounddevice',
                            'zmala_terminal.experimental.astrid.linux_audio',
                            'zmala_terminal.experimental.astrid.audio',
                        }
                    ),
                )
            ),
            flush=True,
        )


if __name__ == '__main__':
    sys.exit(Preview().run())
