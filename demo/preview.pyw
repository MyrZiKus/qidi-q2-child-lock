"""Offline desktop demo. Includes no input, DRM or printer service imports."""

import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from qidi_child_lock import config, ui  # noqa: E402

SCENES = {
    "Idle": None,
    "Heating": ui.JobView("HEATING", 0, 192, 60, 31),
    "Printing": ui.JobView("PRINTING", 62, 245, 75, 37),
    "Paused": ui.JobView("PAUSED", 62, 210, 75, 37),
    "Cooling": ui.JobView("COOLING", 100, 92, 53, 33),
}


def png(frame):
    """Encode the exact 480x272 renderer output using the standard library."""

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rgb = bytearray(ui.W * ui.H * 3)
    for channel in range(3):
        rgb[channel::3] = frame[2 - channel :: 4]
    stride = ui.W * 3
    rows = b"".join(b"\0" + rgb[i : i + stride] for i in range(0, len(rgb), stride))
    header = struct.pack(">2I5B", ui.W, ui.H, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


class Demo:
    def __init__(self):
        self.cfg = None
        self.pin = ""
        self.wrong = False
        self.unlocked = False
        self.scene = "Printing"

    def press(self, key):
        if not key or self.unlocked:
            return
        self.wrong = False
        self.pin = ui.edit_pin(self.pin, key)
        if len(self.pin) == 4:
            if self.cfg is None:
                self.cfg = config.change_pin(config.DEFAULT, self.pin)
            else:
                self.unlocked = config.verify(self.cfg, self.pin)
                self.wrong = not self.unlocked
            self.pin = ""

    def frame(self):
        return ui.render(len(self.pin), self.wrong, job=SCENES[self.scene])


def run():
    import tkinter as tk

    window = tk.Tk()
    window.title("Q2 Child Lock   /   Offline simulator")
    window.configure(bg="#101923")
    window.resizable(False, False)
    model = Demo()
    scale = 2 if window.winfo_screenwidth() >= 1080 and window.winfo_screenheight() >= 800 else 1

    def label(text, color):
        view = tk.Label(window, text=text, fg=color, bg="#101923", font=("Segoe UI", 11))
        view.pack(pady=5)
        return view

    label("SIMULATED DATA    /    NO PRINTER CONNECTION", "#23c2f3")
    buttons = tk.Frame(window, bg="#101923")
    buttons.pack()
    screen = tk.Canvas(
        window, width=ui.W * scale, height=ui.H * scale, highlightthickness=0, bg="#101923"
    )
    screen.pack()
    hint = label("", "#f5faff")
    start = None

    def draw():
        screen.delete("all")
        if model.unlocked:
            screen.create_text(
                240 * scale,
                136 * scale,
                text="UNLOCKED",
                fill="#23c2f3",
                font=("Segoe UI", 18 * scale, "bold"),
            )
            hint.configure(text="Click the screen to lock the simulator again.")
        else:
            screen.image = tk.PhotoImage(data=png(model.frame())).zoom(scale)
            screen.create_image(0, 0, anchor="nw", image=screen.image)
            hint.configure(
                text="Set a temporary four-digit demo PIN. Use the keypad."
                if model.cfg is None
                else "Enter your demo PIN to unlock. Close to forget it."
            )

    def choose(scene):
        nonlocal start
        start = None
        model.scene = scene
        model.unlocked = False
        for button in buttons.winfo_children():
            button.configure(bg="#196581" if button["text"] == scene else "#263749")
        draw()

    def down(event):
        nonlocal start
        start = (event.x // scale, event.y // scale)

    def up(event):
        nonlocal start
        if start is None:
            return
        if model.unlocked:
            model.unlocked = False
        else:
            model.press(ui.hit((start, (event.x // scale, event.y // scale)), [1, 0, 0, 0, 1, 0]))
        start = None
        draw()

    for scene in SCENES:
        tk.Button(
            buttons,
            text=scene,
            command=lambda name=scene: choose(name),
            fg="white",
            font=("Segoe UI", 10),
            relief="flat",
            width=10,
        ).pack(side="left", padx=2)
    screen.bind("<ButtonPress-1>", down)
    screen.bind("<ButtonRelease-1>", up)
    choose(model.scene)
    window.mainloop()


if __name__ == "__main__":
    run()
