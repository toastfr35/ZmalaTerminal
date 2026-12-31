"""Remote controls and on-screen time display for a completed TV recording."""

import os
import time
import tkinter as tk

from zmala_terminal.common.theme import FG, GREEN, BUTTON_GREEN


def minutes(seconds):
    whole, remainder = divmod(max(0, int(seconds)), 60)
    return f"{whole} min {remainder:02d} s"


# @llr LLR-TERM-CONFIG-019
class RecordingControls:
    def __init__(self, root, duration, resume, fd, display=None):
        self.display = display
        self.root = root
        self.duration = duration
        self.resume = resume
        self.fd = fd
        os.set_blocking(fd, False)
        self.position = 0.0
        self.paused = False
        self.until = 0.0
        self.canvas = None
        self.last = None

    def poll(self):
        try:
            commands = os.read(self.fd, 256)
        except BlockingIOError:
            return False
        changed = False
        for command in commands:
            if command == ord("p"):
                self.paused = not self.paused
                changed = True
            elif command in (ord("<"), ord(">")) and self.duration:
                jump = 60 if command == ord(">") else -60
                self.position = max(0, min(self.duration - 1, self.position + jump))
                changed = True
        if changed:
            self.until = time.monotonic() + 4
            self.draw()
            if self.display and self.display.onscreen and self.display.gpu:
                self.display.gpu.tv_present()
        return changed

    def draw(self):
        visible = self.paused or time.monotonic() < self.until
        gpu = self.display.gpu if self.display else None
        key = (int(self.position), self.paused, bool(gpu)) if visible else None
        if self.last == key:
            return
        self.last = key
        if gpu and hasattr(gpu, "tv_progress"):
            if visible:
                panel = self.progress_image()
                gpu.tv_progress(*panel.size, panel.tobytes())
            else:
                gpu.tv_progress(0, 0, None)
            return
        if not visible:
            if self.canvas is not None:
                self.canvas.place_forget()
            return
        if self.canvas is None:
            self.canvas = tk.Canvas(self.root, bg="#0c1120", highlightthickness=0, takefocus=False)
        panel = self.canvas
        panel.delete("all")
        width = int(self.root.winfo_screenwidth() * 0.76)
        scale = width / 1000
        height = round((164 if self.paused else 88) * scale)
        panel.place(relx=0.5, rely=0.94, anchor="s", width=width, height=height)
        tk.Misc.lift(panel)
        font = ("DejaVu Sans", -round(24 * scale), "bold")
        if self.paused:
            y = 46 * scale
            panel.create_line(
                width * 0.38, y, width * 0.62, y, fill=BUTTON_GREEN, width=60 * scale, capstyle="round"
            )
            panel.create_text(width / 2, y, text=self.resume, font=font, fill=FG)
        y = height - 56 * scale
        left, right = 32 * scale, width - 32 * scale
        panel.create_text(left, y, text=minutes(self.position), fill=FG, font=font, anchor="w")
        panel.create_text(
            right,
            y,
            text=minutes(self.duration) if self.duration else "-- min",
            fill=FG,
            font=font,
            anchor="e",
        )
        y = height - 23 * scale
        x = left + (right - left) * min(1, self.position / self.duration if self.duration else 0)
        panel.create_line(left, y, right, y, fill="#495673", width=10 * scale, capstyle="round")
        panel.create_line(left, y, x, y, fill=GREEN, width=10 * scale, capstyle="round")
        r = 9 * scale
        panel.create_oval(x - r, y - r, x + r, y + r, fill=FG, outline="")

    def progress_image(self):
        from PIL import Image, ImageDraw, ImageFont

        height = 164 if self.paused else 88
        panel = Image.new("RGBA", (1000, height), "#0c1120")
        draw = ImageDraw.Draw(panel)
        try:
            font = ImageFont.truetype("DejaVuSans-Bold.ttf", 24)
        except OSError:
            font = ImageFont.load_default()
        if self.paused:
            draw.rounded_rectangle((350, 16, 650, 76), radius=30, fill=BUTTON_GREEN)
            draw.text((500, 46), self.resume, fill=FG, font=font, anchor="mm")
        duration = minutes(self.duration) if self.duration else "-- min"
        draw.text((32, height - 56), minutes(self.position), fill=FG, font=font, anchor="lm")
        draw.text((968, height - 56), duration, fill=FG, font=font, anchor="rm")
        fraction = min(1, self.position / self.duration) if self.duration else 0
        x = 32 + round(936 * fraction)
        y = height - 23
        draw.rounded_rectangle((27, y - 5, 973, y + 5), radius=5, fill="#495673")
        draw.rounded_rectangle((27, y - 5, x + 5, y + 5), radius=5, fill=GREEN)
        draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=FG)
        return panel
