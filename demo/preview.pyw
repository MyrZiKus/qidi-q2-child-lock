"""Offline desktop demo. Includes no input, DRM or printer service imports."""

import struct
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from qidi_child_lock import config, ui  # noqa: E402

SCENES = {
    "Starting": ui.Notice.STARTING,
    "Idle": ui.JobView("IDLE", 0, 34, 28, 27),
    "Heating": ui.JobView("HEATING", 0, 192, 60, 31, targets=(245, 75, 40)),
    "Printing": ui.JobView(
        "PRINTING",
        62,
        244,
        75,
        37,
        targets=(245, 75, 40),
        filename="Подставка для колонки.gcode",
        layer=186,
        layers=300,
        remaining=154,
        finish="21:45",
    ),
    "Paused": ui.JobView(
        "PAUSED",
        62,
        210,
        75,
        37,
        targets=(210, 75, 40),
        filename="Подставка для колонки.gcode",
        layer=186,
        layers=300,
        remaining=154,
        message="Закончился филамент",
    ),
    "Cooling": ui.JobView("COOLING", 100, 92, 53, 33),
    "Finished": ui.JobView("FINISHED", 100, 32, 29, 26),
    "No data": ui.Notice.UNAVAILABLE,
    "Fault": ui.Fault("Потеряна связь с контроллером"),
}


SCENE_NAMES = {
    "Starting": "Запуск",
    "Idle": "Простой",
    "Heating": "Нагрев",
    "Printing": "Печать",
    "Paused": "Пауза",
    "Cooling": "Остывание",
    "Finished": "Готово",
    "No data": "Нет данных",
    "Fault": "Ошибка",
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
    def __init__(self, clock=time.monotonic, *, with_stop=False):
        self.clock = clock
        self.cfg = None
        self.scene = "Printing"
        self.phase = 0
        self.unlocked = False
        self.relock_at = None
        self.stop = ui.StopState.READY if with_stop else None
        self.hold = ui.StopHold()
        self.hide()

    def choose(self, scene):
        self.hold.cancel()
        self.scene = scene
        if self.stop:
            self.stop = ui.StopState.READY

    def down(self, point):
        self.hold.cancel()
        if self.stop and ui.is_printing(SCENES[self.scene]) and ui.contains(ui.STOP, point):
            self.hold.begin(point, self.clock())
            return None
        return point

    def hide(self):
        self.until = None
        self.pin = ""
        self.wrong = False

    def animate_startup(self):
        if self.scene == "Starting" and self.until is None and not self.unlocked:
            phase = int(self.clock() * 2) % 3
            if phase != self.phase:
                self.phase = phase
                return True
        return False

    def expire(self):
        previous = self.hold.progress
        if self.stop and self.hold.advance(self.clock()):
            self.stop = ui.StopState.DEMO
            self.unlocked = False
            self.relock_at = None
            self.hide()
            return True
        if self.unlocked and self.clock() >= self.relock_at:
            self.unlocked = False
            self.relock_at = None
            self.hide()
            return True
        if self.until is not None and self.clock() >= self.until:
            self.hide()
            return True
        return previous != self.hold.progress

    def up(self, start, end):
        self.hold.cancel()
        if start is None or self.expire():
            return
        if self.unlocked:
            self.unlocked = False
            self.relock_at = None
            self.hide()
            return
        key = ui.hit((start, end), [1, 0, 0, 0, 1, 0], keypad=self.until is not None)
        self.press(key)

    def press(self, key):
        if not key or self.unlocked:
            return
        if self.until is None and key != "PIN":
            return
        self.until = self.clock() + ui.PIN_TIMEOUT
        self.wrong = False
        self.pin = ui.edit_pin(self.pin, key)
        if len(self.pin) == 4:
            if self.cfg is None:
                self.cfg = config.change_pin(config.DEFAULT, self.pin)
                self.hide()
            else:
                self.unlocked = config.verify(self.cfg, self.pin)
                self.wrong = not self.unlocked
                if self.unlocked:
                    self.relock_at = self.clock() + config.DEFAULT["timeout"]
                    self.hide()
            self.pin = ""

    def frame(self):
        return ui.render(
            len(self.pin),
            self.wrong,
            job=SCENES[self.scene],
            keypad=self.until is not None,
            unlocked=self.unlocked,
            stop=self.stop,
            hold=self.hold.progress,
            phase=self.phase,
        )


def snapshots():
    """Named review frames, with synthetic temperatures and no PIN material."""
    for scene in ("Idle", "Printing", "Finished"):
        yield scene.lower(), ui.render(job=SCENES[scene], keypad=False)
    job = SCENES["Printing"]
    yield "keypad", ui.render(2, job=job)
    for name, keypad, progress in (
        ("stop", False, 0),
        ("stop-keypad", True, 0),
        ("stop-hold", True, 20),
    ):
        yield (
            name,
            ui.render(
                2 if keypad else 0, job=job, keypad=keypad, stop=ui.StopState.READY, hold=progress
            ),
        )


def run_panel():
    """Simulate an application that already owns its controls. No device I/O."""
    import secrets
    import tkinter as tk

    from qidi_child_lock.panel import ActionLock

    root = tk.Tk()
    root.title("Q2   /   Host controls   /   Offline")
    root.configure(bg="#10151e", padx=22, pady=18)
    code = f"{secrets.randbelow(10000):04d}"
    guard = ActionLock(config.change_pin(dict(config.DEFAULT, auto=True), code))
    held = set()
    message = tk.StringVar(value="No action")
    state = tk.StringVar()
    scene = tk.StringVar(value="Idle")

    def label(**kw):
        tk.Label(root, fg="#e1edf6", bg="#10151e", font=("Segoe UI", 12), **kw).pack(pady=5)

    def row():
        box = tk.Frame(root, bg="#10151e")
        box.pack(pady=3)
        return box

    def button(box, name, width=10, color="#263749", **kw):
        b = tk.Button(
            box,
            text=name,
            width=width,
            bg=color,
            fg="white",
            relief="flat",
            font=("Segoe UI", 11),
            **kw,
        )
        b.pack(side="left", padx=3, ipady=5)
        return b

    label(text="OFFLINE   /   NO PRINTER CONNECTION")
    label(text=f"Temporary demo PIN   {code}     ·     Auto-lock   60 s")
    modes = row()
    for name in ("Idle", "Printing", "Finished", "No data"):

        def select(n=name):
            scene.set(n)
            guard.cancel()

        button(modes, name, command=select)
    label(textvariable=state)
    controls = row()

    def ordinary(name):
        widget = button(controls, name, width=12)
        ticket = None

        def press(_):
            nonlocal ticket
            ticket = guard.begin(widget)

        def release(event):
            nonlocal ticket
            inside = widget.winfo_containing(event.x_root, event.y_root) is widget
            allowed = guard.finish(widget if inside else None, ticket)
            ticket = None
            message.set(name + ("  /  allowed in simulator" if allowed else "  /  blocked"))

        widget.bind("<ButtonPress-1>", press)
        widget.bind("<ButtonRelease-1>", release)

    for name in ("Unload", "Move", "Cancel print"):
        ordinary(name)

    # The host owns this callback. It never consults a lock, PIN, or status feed.
    stop = button(controls, "STOP", width=8, color="#963d3d")
    stop.bind("<ButtonPress-1>", lambda _: message.set("Host STOP  /  simulated"))
    label(textvariable=message)
    for keys in ("123", "456", "789", "C0<"):
        keys_row = row()
        for digit in keys:
            button(keys_row, digit, command=lambda d=digit: guard.key(d))
    button(row(), "Lock now", width=32, command=guard.lock)
    root.bind_all("<ButtonPress-1>", lambda e: held.add(e.num), add="+")
    root.bind_all("<ButtonRelease-1>", lambda e: held.discard(e.num), add="+")

    def refresh():
        guard.tick(contacts=bool(held))
        status = "LOCKED" if guard.locked else "OPEN"
        if guard.checking:
            status = "Checking"
        elif guard.wrong:
            status = "Incorrect PIN"
        state.set(f"{scene.get()}    /    {status}    {'●' * guard.count}")
        root.after(40, refresh)

    refresh()
    root.mainloop()


def run():
    import tkinter as tk

    window = tk.Tk()
    window.title("Q2 Child Lock   /   Предпросмотр")
    window.configure(bg="#10151e")
    window.resizable(False, False)
    model = Demo(with_stop="--with-stop" in sys.argv)
    scale = 2 if window.winfo_screenwidth() >= 1080 and window.winfo_screenheight() >= 800 else 1

    def label(text, color):
        view = tk.Label(window, text=text, fg=color, bg="#10151e", font=("Segoe UI", 11))
        view.pack(pady=5)
        return view

    label("Демонстрация    /    Без подключения к принтеру", "#75bcff")
    buttons = tk.Frame(window, bg="#10151e")
    buttons.pack()
    screen = tk.Canvas(
        window, width=ui.W * scale, height=ui.H * scale, highlightthickness=0, bg="#10151e"
    )
    screen.pack()
    hint = label("", "#f5faff")
    start = None

    def draw():
        screen.delete("all")
        screen.image = tk.PhotoImage(data=png(model.frame())).zoom(scale)
        screen.create_image(0, 0, anchor="nw", image=screen.image)
        if model.hold.progress:
            hint.configure(text="Держите 2 с. Для отмены отпустите или уведите палец.")
        elif model.stop is ui.StopState.DEMO:
            hint.configure(text="Имитация остановки. Выберите режим для сброса.")
        elif model.unlocked:
            hint.configure(text="Коснитесь экрана для блокировки или подождите 60 с.")
        else:
            hint.configure(
                text="Нажмите замок слева вверху и задайте тестовый PIN из 4 цифр."
                if model.cfg is None
                else "Нажмите замок и введите PIN. Закрытие окна сбросит код."
            )

    def choose(scene):
        nonlocal start
        start = None
        model.choose(scene)
        for button in buttons.winfo_children():
            button.configure(bg="#196581" if button["text"] == SCENE_NAMES[scene] else "#263749")
        draw()

    def down(event):
        nonlocal start
        start = model.down((event.x // scale, event.y // scale))
        if start is None:
            draw()

    def up(event):
        nonlocal start
        model.up(start, (event.x // scale, event.y // scale))
        start = None
        draw()

    def move(event):
        if model.hold.progress:
            model.hold.move((event.x // scale, event.y // scale))
            if not model.hold.progress:
                draw()

    def cancel(event):
        nonlocal start
        start = None
        if model.hold.progress:
            model.hold.cancel()
            draw()

    def tick():
        nonlocal start
        if model.expire():
            start = None
            draw()
        elif model.animate_startup():
            draw()
        window.after(50, tick)

    def toggle():
        nonlocal start
        start = None
        model.hold.cancel()
        model.stop = ui.StopState.READY if variant.get() else None
        draw()

    variant = tk.BooleanVar(value=model.stop is not None)
    tk.Checkbutton(
        window,
        text="Показывать «Стоп» во время печати",
        variable=variant,
        command=toggle,
        bg="#10151e",
        fg="white",
        selectcolor="#263749",
    ).pack(pady=5)

    for scene in SCENES:
        tk.Button(
            buttons,
            text=SCENE_NAMES[scene],
            command=lambda name=scene: choose(name),
            fg="white",
            font=("Segoe UI", 10),
            relief="flat",
            width=10 if scale == 2 else 0,
        ).pack(side="left", padx=2)
    screen.bind("<ButtonPress-1>", down)
    screen.bind("<B1-Motion>", move)
    screen.bind("<Leave>", cancel)
    window.bind("<FocusOut>", cancel)
    screen.bind("<ButtonRelease-1>", up)
    choose(model.scene)
    tick()
    window.mainloop()


if __name__ == "__main__":
    if "--snapshots" in sys.argv:
        folder = Path(__file__).resolve().parent
        for name, frame in snapshots():
            (folder / f"{name}.png").write_bytes(png(frame))
            if name == "keypad":
                (folder.parent / "preview.png").write_bytes(png(frame))
    elif "--panel" in sys.argv:
        run_panel()
    else:
        run()
