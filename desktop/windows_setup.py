"""Bilingual Windows GUI. Opening the window and changing previews are local only."""

import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import diagnostics
import installer
import recovery
from labels import TEXT
from setup_q2 import ROOT

from qidi_child_lock import ui

DARK = "#101824"
PANEL = "#223245"
BLUE = "#1263db"
INK = "#16283e"
GRAY = "#50657d"
LIGHT = "#e9f1fb"
WHITE = "#ffffff"
SCREEN_NAMES = {"ru": "Русский", "en": "English"}


def preview(screen, variant, keypad):
    """Render the same pixels as the Q2. Tk accepts a binary RGB PPM."""
    job = ui.JobView(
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
    )
    pixels = ui.render(
        2 if keypad else 0,
        job=job,
        keypad=keypad,
        language=screen,
        stop=ui.StopState.READY if variant == "stop" else None,
    )
    rgb = bytearray(ui.W * ui.H * 3)
    for channel in range(3):
        rgb[channel::3] = pixels[2 - channel :: 4]
    return tk.PhotoImage(data=f"P6\n{ui.W} {ui.H}\n255\n".encode() + rgb, format="PPM")


class Confirmation(simpledialog.Dialog):
    """Local operation summary. Only the action button can approve a request."""

    def __init__(
        self, parent, t, action, destination, rows, note, *, has_pin=False, boot_choice=None
    ):
        self.t, self.action = t, action
        self.destination, self.rows, self.note = destination, rows, note
        self.has_pin = has_pin
        self.boot_choice = boot_choice
        self.startup = False
        super().__init__(parent, t("confirm"))

    def body(self, master):
        self.configure(bg=WHITE)
        self.resizable(False, False)
        master.configure(bg=WHITE, padx=19, pady=14)

        def line(parent, text, size=15, color=INK, bold=False, gap=0):
            tk.Label(
                parent,
                text=text,
                wraplength=500,
                anchor="w",
                justify="left",
                font=("Segoe UI", -size, "bold" if bold else "normal"),
                bg=parent["bg"],
                fg=color,
                bd=0,
                padx=0,
                pady=0,
            ).pack(fill="x", pady=(gap, 0))

        line(master, self.destination, 12 if len(self.destination) > 80 else 15, BLUE, True)
        line(
            master,
            self.t(self.action + "_question"),
            20 if self.action == "install" else 16,
            gap=10,
            bold=True,
        )
        if self.action == "install":
            line(master, self.t("activation_note"), gap=6)
        if self.rows:
            panel = tk.Frame(
                master,
                bg=WHITE,
                padx=16,
                pady=9,
                highlightthickness=1,
                highlightbackground="#d4e0ea",
            )
            panel.pack(fill="x", pady=(15, 0))
            panel.columnconfigure(1, weight=1)
            for i, (key, value) in enumerate(self.rows):
                for j, text in enumerate((key, value)):
                    tk.Label(
                        panel,
                        text=text,
                        font=("Segoe UI", -15, "bold" if j else "normal"),
                        fg=INK if j else GRAY,
                        bg=panel["bg"],
                        bd=0,
                        padx=0,
                        pady=3,
                    ).grid(row=i, column=j, sticky="w", padx=(24 if j else 0, 0))
        if self.note:
            line(master, self.note, gap=14)
        if self.action in ("install", "update"):
            updating = self.action == "update"
            initial = self.boot_choice if updating else False
            self.boot = tk.IntVar(self, -1 if initial is None else int(initial))
            hint = tk.StringVar(self)

            def explain():
                if updating:
                    key = {-1: "boot_keep", 0: "boot_off", 1: "boot_existing"}[self.boot.get()]
                else:
                    key = "boot_note" if self.has_pin else "boot_pin"
                hint.set(self.t(key))

            explain()
            style = ttk.Style(self)
            style.configure(
                "Boot.TCheckbutton",
                font=("Segoe UI", -15, "bold"),
                background=WHITE,
                foreground=INK,
            )
            self.boot_button = ttk.Checkbutton(
                master,
                text=self.t("startup"),
                variable=self.boot,
                style="Boot.TCheckbutton",
                command=explain,
                state="normal" if updating or self.has_pin else "disabled",
            )
            if initial is None:
                self.boot_button.state(["alternate"])
            self.boot_button.pack(anchor="w", pady=(12, 0))
            tk.Label(
                master,
                textvariable=hint,
                anchor="w",
                justify="left",
                wraplength=500,
                font=("Segoe UI", -14),
                fg=GRAY,
                bg=WHITE,
                padx=0,
                pady=0,
                bd=0,
            ).pack(fill="x", pady=(2, 0))
        tk.Label(
            master,
            text=self.t(
                "supervise_ready"
                if self.action in installer.READY_ACTIONS or self.action == "backup"
                else "supervise"
            ),
            wraplength=474,
            anchor="w",
            justify="left",
            bg="#fff5df",
            fg="#794400",
            font=("Segoe UI", -14),
            padx=13,
            pady=10,
            bd=0,
        ).pack(fill="x", pady=(15, 0))

    def buttonbox(self):
        bar = tk.Frame(self, bg=WHITE)
        bar.pack(anchor="e", padx=24, pady=(0, 20))
        key = "apply" if self.action == "settings" else self.action
        color = "#ae2837" if self.action == "remove" else BLUE
        for approve in (False, True):
            command = self.ok if approve else self.cancel
            button = tk.Button(
                bar,
                text=self.t(key if approve else "cancel"),
                command=command,
                font=("Segoe UI", -15, "bold"),
                padx=19,
                pady=7,
                cursor="hand2",
                fg=WHITE if approve else INK,
                bg=color if approve else LIGHT,
                bd=0,
                relief="flat",
                highlightthickness=1,
                highlightcolor=INK,
                highlightbackground=WHITE,
            )
            button.pack(side="left", padx=(10, 0))
            button.bind("<Return>", command)
            if not approve:
                self.initial_focus = button
            else:
                self.approve = button
        self.bind("<Escape>", self.cancel)

    def apply(self):
        self.result = True
        if self.action == "update":
            self.startup = {-1: None, 0: False, 1: True}[self.boot.get()]
        elif self.action == "install" and self.has_pin:
            self.startup = bool(self.boot.get())


class HardwareStep(Confirmation):
    """Every capture and the final write require separate, local confirmation."""

    def __init__(self, parent, t, destination, stage, version, plane, start):
        self.stage, self.version, self.plane, self.start = stage, version, plane, start
        super().__init__(parent, t, "guide_" + stage, destination, [], "")

    def body(self, master):
        self.configure(bg=WHITE)
        self.resizable(False, False)
        master.configure(bg=WHITE, padx=19, pady=14)

        def line(text, size=15, color=INK, bold=False):
            tk.Label(
                master,
                text=text,
                wraplength=500,
                anchor="w",
                justify="left",
                font=("Segoe UI", -size, "bold" if bold else "normal"),
                bg=WHITE,
                fg=color,
                padx=0,
                pady=0,
                bd=0,
            ).pack(fill="x", pady=(0, 9))

        line(self.destination, 13, BLUE, True)
        line(self.t(self.action + "_title"), 20, INK, True)
        line(self.t("guide_device").format(self.version, self.plane), 14, GRAY)
        line(self.t(self.action + "_note"))
        line(
            self.t("guide_" + self.start if self.stage == "save" else "guide_limit"),
            14,
            "#914300",
            True,
        )
        self.checked = tk.BooleanVar(self)
        self.mode = tk.StringVar(self)
        style = dict(
            wraplength=465,
            justify="left",
            anchor="w",
            bg=WHITE,
            fg=INK,
            activebackground=WHITE,
            font=("Segoe UI", -15),
            cursor="hand2",
        )
        tk.Checkbutton(
            master,
            text=self.t(self.action + "_check"),
            variable=self.checked,
            command=self.refresh,
            **style,
        ).pack(fill="x", pady=4)
        if self.stage == "save":
            for mode in ("panel", "stock"):
                tk.Radiobutton(
                    master,
                    text=self.t("guide_" + mode),
                    variable=self.mode,
                    value=mode,
                    tristatevalue="mixed",
                    command=self.refresh,
                    **style,
                ).pack(fill="x", pady=4)

    def buttonbox(self):
        super().buttonbox()
        self.refresh()
        self.expiry = self.after(175000, self.cancel)

    def destroy(self):
        if hasattr(self, "expiry"):
            self.after_cancel(self.expiry)
        super().destroy()

    def refresh(self):
        ready = self.checked.get() and (
            self.stage != "save" or self.mode.get() in ("panel", "stock")
        )
        self.approve.configure(
            state="normal" if ready else "disabled",
            bg=BLUE if ready else LIGHT,
            disabledforeground=GRAY,
        )
        return ready

    def validate(self):
        return self.refresh()

    def apply(self):
        self.result = self.mode.get() if self.stage == "save" else self.stage


class Wizard:
    def __init__(self, root):
        self.root = root
        if sys.platform == "win32":
            root.iconbitmap(default=str(ROOT / "desktop/child-lock.ico"))
        root.title(f"QIDI Q2 Child Lock   ·   {installer.VERSION}")
        root.geometry("1000x622")
        root.resizable(False, False)
        root.configure(bg=WHITE)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.lang = 0
        self.screen = "ru"
        self.tab = "connect"
        self.variant = "standard"
        self.from_copy = False
        self.keypad = False
        self.keys = installer.SessionKeys()
        self.boot_choice = None
        self.report_target = None
        self.next_step = None
        self.fields = {
            key: tk.StringVar(root, value)
            for key, value in {
                "host": "",
                "port": "22",
                "user": "mks",
                "password": "",
                "sudo": "",
                "pin": "",
                "repeat": "",
                "timeout": "",
            }.items()
        }
        for key in ("host", "user", "port"):
            self.fields[key].trace_add("write", self.reset_target)
        self.messages = queue.Queue()
        self.busy = False
        self.result = "empty"
        self.detail = ""
        self.last = ""
        self.art = {}
        self.draw()

    def t(self, key):
        return TEXT[key][self.lang]

    def reset_target(self, *_):
        self.report_target = None
        self.next_step = None
        self.boot_choice = None
        for key in ("password", "sudo", "pin", "repeat"):
            self.fields[key].set("")

    def close(self):
        if self.busy:
            messagebox.showinfo(self.t("title"), self.t("wait"), parent=self.root)
        else:
            self.reset_target()
            self.root.destroy()

    def choose(self, **changes):
        self.__dict__.update(changes)
        self.draw()

    def draw(self):
        for widget in self.root.winfo_children():
            widget.destroy()
        left = tk.Frame(self.root, bg=DARK)
        left.place(x=0, y=0, width=536, height=622)

        def label(parent, text, x, y, w, size=14, color=INK, bold=False):
            tk.Label(
                parent,
                text=text,
                anchor="w",
                justify="left",
                wraplength=w,
                font=("Segoe UI", -size, "bold" if bold else "normal"),
                fg=color,
                bg=parent["bg"],
                bd=0,
                padx=0,
                pady=0,
            ).place(x=x, y=y, width=w)

        def button(parent, text, x, y, w, func, bg=LIGHT, fg=BLUE, h=38):
            btn = tk.Button(
                parent,
                text=text,
                command=func,
                bg=bg,
                fg=fg,
                font=("Segoe UI", -14, "bold"),
                bd=0,
                relief="flat",
                cursor="hand2",
                highlightthickness=0,
                activebackground="#285baa",
                activeforeground=WHITE,
                state="disabled" if self.busy else "normal",
                disabledforeground="#8395ab",
            )
            btn.place(x=x, y=y, width=w, height=h)
            return btn

        def field(key, x, y, w, secret=False):
            label(self.root, self.t(key), x, y, w, 14, GRAY, True)
            frame = tk.Frame(self.root, bg="#bccdde")
            frame.place(x=x, y=y + 24, width=w, height=39)
            entry = tk.Entry(
                frame,
                textvariable=self.fields[key],
                show="●" if secret else "",
                bg="#f8fafc",
                fg=INK,
                insertbackground=BLUE,
                font=("Segoe UI", -16),
                relief="flat",
                bd=0,
                highlightthickness=0,
                exportselection=False,
            )
            tk.Frame(frame, bg="#f8fafc").place(x=1, y=1, width=w - 2, height=37)
            entry.place(x=9, y=1, width=w - 18, height=37)
            entry.lift()
            entry.bind("<FocusIn>", lambda _: frame.configure(bg=BLUE))
            entry.bind("<FocusOut>", lambda _: frame.configure(bg="#bccdde"))
            return entry

        mark = tk.Canvas(left, width=42, height=42, bg=DARK, highlightthickness=0)
        mark.place(x=28, y=25)
        mark.create_oval(0, 0, 41, 41, fill="#223955", outline="")
        mark.create_arc(14, 8, 27, 24, start=0, extent=180, outline="#80c7ff", style="arc", width=3)
        mark.create_rectangle(11, 16, 30, 30, fill="#80c7ff", outline="")
        mark.create_oval(19, 20, 22, 25, fill=DARK, outline="")
        label(left, "QIDI Q2  /  Child Lock", 82, 29, 294, 23, WHITE, True)
        label(left, f"v{installer.VERSION}   ALPHA", 401, 37, 112, 13, "#a9bed5", True)
        label(left, self.t("preview"), 28, 94, 226, 18, WHITE, True)
        for i, key in enumerate(("printing", "keypad")):
            button(
                left,
                self.t(key),
                291 + i * 110,
                89,
                107,
                lambda v=i: self.choose(keypad=v),
                "#335577" if self.keypad == i else PANEL,
                WHITE,
                32,
            )
        tk.Frame(left, bg="#35475b").place(x=27, y=135, width=482, height=274)
        image = self.screen, self.variant, self.keypad
        if image not in self.art:
            self.art[image] = preview(*image)
        tk.Label(left, image=self.art[image], bd=0, highlightthickness=0).place(
            x=28, y=136, width=480, height=272
        )
        label(left, self.t("screen_language"), 28, 427, 139, 14, WHITE, True)
        for i, (code, name) in enumerate(SCREEN_NAMES.items()):
            button(
                left,
                name,
                170 + i * 80,
                419,
                77,
                lambda v=code: self.choose(screen=v),
                BLUE if self.screen == code else PANEL,
                WHITE,
                35,
            )
        button(
            left,
            self.t("language"),
            340,
            419,
            168,
            lambda: self.start("language"),
            PANEL,
            WHITE,
            35,
        )
        label(left, self.t("variant"), 28, 470, 244, 16, WHITE, True)
        label(left, "●  " + self.t("offline"), 346, 472, 170, 13, "#8dc8ef")
        for i, key in enumerate(("standard", "stop")):
            chosen = self.variant == key
            button(
                left,
                ("✓   " if chosen else "") + self.t(key),
                28 + i * 244,
                500,
                236,
                lambda v=key: self.choose(variant=v),
                BLUE if chosen else PANEL,
                WHITE,
                42,
            )
        label(left, self.t(self.variant + "_note"), 28, 553, 476, 15, "#c8d8ec")

        r = self.root
        label(r, self.t("title"), 566, 25, 280, 27, INK, True)
        for i, name in enumerate(("RU", "EN")):
            button(
                r,
                name,
                879 + i * 46,
                31,
                44,
                lambda v=i: self.choose(lang=v),
                LIGHT if self.lang == i else WHITE,
                BLUE if self.lang == i else GRAY,
                30,
            )
        tk.Frame(r, bg="#d4e0ea").place(x=566, y=125, width=404, height=1)
        x = 566
        for key, width in (("connect", 126), ("options", 108), ("versions", 90), ("report", 80)):
            button(
                r,
                self.t(key),
                x,
                85,
                width,
                lambda v=key: self.choose(tab=v),
                WHITE,
                BLUE if self.tab == key else GRAY,
                39,
            )
            if self.tab == key or (self.tab == "firmware" and key == "versions"):
                tk.Frame(r, bg=BLUE).place(x=x, y=123, width=width, height=3)
            x += width
        if self.tab == "connect":
            field("host", 566, 147, 296).focus_set()
            field("port", 874, 147, 96)
            field("user", 566, 224, 150)
            field("password", 728, 224, 242, True)
            field("sudo", 566, 301, 404, True)
            label(r, self.t("credentials"), 566, 372, 404, 13, GRAY)
            button(r, self.t("diagnose"), 566, 412, 174, lambda: self.start("diagnose"))
            button(r, self.t("check"), 748, 412, 222, lambda: self.start("check"))
            button(r, self.t("update"), 566, 457, 174, lambda: self.start("update"))
            button(r, self.t("backup"), 748, 457, 222, lambda: self.start("backup"))
        elif self.tab == "options":
            field("pin", 566, 147, 196, True)
            field("repeat", 774, 147, 196, True)
            label(r, self.t("pin_note"), 566, 222, 404, 14, GRAY)
            field("timeout", 566, 267, 404)
            label(r, self.t("delay_note"), 566, 336, 404, 13, GRAY)
            button(r, self.t("settings"), 566, 373, 404, lambda: self.start("settings"))
            button(
                r, self.t("hardware"), 566, 415, 404, lambda: self.start("hardware"), BLUE, WHITE
            )
            button(r, self.t("enable_boot"), 566, 457, 195, lambda: self.start("enable_boot"))
            button(r, self.t("disable_boot"), 769, 457, 201, lambda: self.start("disable_boot"))
        elif self.tab == "versions":
            label(r, self.t("update_title").format(installer.VERSION), 566, 147, 404, 17, INK, True)
            label(r, self.t("update_note"), 566, 179, 404, 14, GRAY)
            button(r, self.t("update"), 566, 250, 404, lambda: self.start("update"), BLUE, WHITE)
            tk.Frame(r, bg="#d4e0ea").place(x=566, y=313, width=404, height=1)
            label(r, self.t("rollback_title"), 566, 335, 404, 17, INK, True)
            label(r, self.t("rollback_note"), 566, 367, 404, 14, GRAY)
            button(r, self.t("rollback"), 566, 445, 404, lambda: self.start("rollback"))
        elif self.tab == "firmware":
            label(r, self.t("before_fw"), 566, 147, 404, 17, INK, True)
            label(r, self.t("before_note"), 566, 179, 404, 14, GRAY)
            button(r, self.t("prepare"), 566, 250, 404, lambda: self.start("prepare"), BLUE, WHITE)
            tk.Frame(r, bg="#d4e0ea").place(x=566, y=313, width=404, height=1)
            label(r, self.t("after_fw"), 566, 335, 404, 17, INK, True)
            label(r, self.t("after_note"), 566, 367, 404, 14, GRAY)
            button(r, self.t("diagnose"), 566, 445, 194, lambda: self.start("diagnose"))
            button(r, self.t("load_copy"), 768, 445, 202, self.load_copy)
        else:
            ok = self.result.endswith("_ok")
            color = (
                "#097455"
                if ok
                else GRAY
                if self.result in ("empty", "busy", "cancelled", "current")
                else "#b4333c"
            )
            if self.last:
                title = "check_title" if self.last == "check" else self.last
                if (
                    self.last == "detect"
                    and isinstance(self.detail, dict)
                    and self.detail["files"] in ("same", "other")
                ):
                    title = "detected"
                label(r, self.t(title), 566, 146, 404, 16, INK, True)
            message = self.t(self.result)
            if self.next_step == "set_pin" and self.result == "install_ok":
                message = self.t("missing_pin")
            elif self.next_step == "set_pin" and self.result == "update_ok":
                message = self.t("updated_no_pin")
            shortcuts = self.result in ("exists", "backup_ok")
            if isinstance(self.detail, dict):
                advice = diagnostics.guidance(self.detail)
                message = diagnostics.GUIDANCE[advice][self.lang]
                color = GRAY if advice in ("info", "absent") else "#9a5000"
                shortcuts = (
                    self.detail["files"] in ("same", "other") and self.detail["pending"] == "absent"
                )
                if (
                    self.last in ("check", "detect")
                    and shortcuts
                    and advice in ("info", "qualifying")
                ):
                    same = self.detail["files"] == "same"
                    if self.detail["pin"] == "configured":
                        message = self.t("saved_pin" if same else "update_saved_pin")
                    elif self.detail["pin"] == "unset":
                        message = self.t("missing_pin")
                    else:
                        message = self.t("matched" if same else "managed")
                button(r, self.t("save_report"), 810, 137, 160, self.save_report, h=33)
            target = tuple(self.fields[k].get().strip() for k in ("host", "user", "port"))
            shortcuts = shortcuts and target == self.report_target
            current = shortcuts and isinstance(self.detail, dict) and self.detail["files"] == "same"
            panel_action = diagnostics.panel_action(self.detail) if current else None
            test_from_report = panel_action == "hardware"
            if test_from_report:
                button(
                    r,
                    self.t("hardware"),
                    566,
                    413,
                    404,
                    lambda: self.start("hardware"),
                    BLUE,
                    WHITE,
                )
            step = None
            if target == self.report_target and not self.busy and not shortcuts:
                step = {
                    "not_installed": "install",
                    "boot_pin": "set_pin",
                    "trial_failed": "hardware",
                    "trial_expired": "hardware",
                    "qualified_off_ok": "enable_boot",
                }.get(self.result, self.next_step)
            if step:
                button(
                    r,
                    self.t(step),
                    566,
                    457,
                    404,
                    (lambda: self.choose(tab="options"))
                    if step == "set_pin"
                    else lambda: self.start(step),
                    BLUE,
                    WHITE,
                )
            if shortcuts:
                if not current:
                    primary = "update"
                elif panel_action == "set_pin":
                    primary = "set_pin"
                elif (
                    self.detail["pin"] == "configured"
                    and self.detail["guard"] == "inactive"
                    and self.detail["startup"] == "disabled"
                ):
                    primary = "enable_boot"
                else:
                    primary = "options"
                button(
                    r,
                    self.t(primary),
                    566,
                    457,
                    195,
                    (lambda: self.choose(tab="options"))
                    if primary in ("set_pin", "options")
                    else lambda: self.start(primary),
                    BLUE,
                    WHITE,
                )
                button(r, self.t("backup"), 769, 457, 201, lambda: self.start("backup"))
            label(r, message, 566, 176, 404, 15, color)
            if self.busy:
                bar = ttk.Progressbar(r, mode="indeterminate")
                bar.place(x=566, y=260, width=404, height=5)
                bar.start()
            elif self.detail:
                box = tk.Text(
                    r,
                    font=("Consolas", -12),
                    wrap="char",
                    fg=INK,
                    bg="#f2f6fb",
                    padx=9,
                    pady=8,
                    bd=0,
                    highlightthickness=0,
                )
                text = (
                    "\n".join(diagnostics.rows(self.detail, self.lang))
                    if isinstance(self.detail, dict)
                    else self.detail
                )
                box.insert("1.0", text)
                box.configure(state="disabled")
                scroll = ttk.Scrollbar(r, command=box.yview)
                box.configure(yscrollcommand=scroll.set)
                top = 245 if isinstance(self.detail, dict) else 265
                bottom = 445 if shortcuts or step else 495
                if test_from_report:
                    bottom = 401
                box.place(x=566, y=top, width=388, height=bottom - top)
                scroll.place(x=954, y=top, width=16, height=bottom - top)
        tk.Frame(r, bg="#d4e0ea").place(x=566, y=508, width=404, height=1)
        note = "reenter" if self.tab == "report" and self.last and not self.busy else "inactive"
        label(r, self.t("fw_notice" if self.tab == "firmware" else note), 566, 521, 404, 14, GRAY)
        if self.tab == "versions" or (self.tab == "report" and isinstance(self.detail, dict)):
            button(r, self.t("connect"), 566, 554, 170, lambda: self.choose(tab="connect"), h=43)
            if self.tab == "versions":
                button(
                    r, self.t("firmware"), 746, 554, 224, lambda: self.choose(tab="firmware"), h=43
                )
            else:
                button(
                    r,
                    self.t("compare_copy"),
                    746,
                    554,
                    224,
                    lambda: self.load_copy(compare=True),
                    h=43,
                )
            return
        if self.tab in ("report", "firmware"):
            button(
                r,
                self.t("back"),
                566,
                554,
                404,
                lambda: self.choose(tab="connect"),
                LIGHT if self.tab == "firmware" else BLUE,
                BLUE if self.tab == "firmware" else WHITE,
                43,
            )
            return
        button(
            r,
            self.t("remove"),
            566,
            554,
            120,
            lambda: self.start("remove"),
            "#fff1f1",
            "#ae2837",
            43,
        )
        button(r, self.t("install"), 698, 554, 272, lambda: self.start("install"), BLUE, WHITE, 43)

    def save_report(self):
        if not isinstance(self.detail, dict):
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title=self.t("save_report"),
            initialfile="QidiChildLock-report.txt",
            defaultextension=".txt",
            filetypes=[("Text", "*.txt")],
        )
        if path:
            try:
                Path(path).write_text(
                    diagnostics.render(self.detail, self.lang) + "\n", encoding="utf-8"
                )
            except OSError:
                messagebox.showwarning(self.t("title"), self.t("save_error"), parent=self.root)

    def copy_dialog(self, create):
        dialog = filedialog.asksaveasfilename if create else filedialog.askopenfilename
        options = dict(
            parent=self.root,
            title=self.t("copy_name"),
            defaultextension=".q2lock",
            filetypes=[("Q2 Child Lock", "*.q2lock")],
        )
        if create:
            options["confirmoverwrite"] = False
        while True:
            path = dialog(**options)
            if not path:
                return None
            if not create or not (Path(path).exists() or Path(path).is_symlink()):
                break
            messagebox.showwarning(self.t("copy_name"), self.t("copy_exists"), parent=self.root)

        def prompt(key):
            return simpledialog.askstring(
                self.t("copy_name"), self.t(key), parent=self.root, show="●"
            )

        password = prompt("copy_password")
        if password is None:
            return None
        if create:
            repeat = prompt("copy_repeat")
            if repeat is None:
                return None
            if password != repeat or len(password.strip()) < 12:
                messagebox.showwarning(
                    self.t("copy_name"), self.t("copy_mismatch"), parent=self.root
                )
                return None
        return path, password

    def load_copy(self, compare=False):
        args = self.copy_dialog(False)
        if not args:
            return
        try:
            data = recovery.load(*args)
        except (ValueError, OSError, ImportError, RecursionError):
            messagebox.showwarning(self.t("copy_name"), self.t("copy_bad"), parent=self.root)
            return
        if compare:
            lines = []
            for key in recovery.ENVIRONMENT:
                before, after = data[key], self.detail[key]

                def fmt(value):
                    return (
                        diagnostics.VALUES[value][self.lang]
                        if value in diagnostics.VALUES
                        else value
                    )

                lines.append(
                    f"{diagnostics.FIELDS[key][self.lang]}    {fmt(before)}  →  {fmt(after)}"
                )
            text = self.t("comparison") + "\n\n" + "\n".join(lines)
        else:
            self.fields["timeout"].set(str(data["timeout"]))
            self.fields["pin"].set("")
            self.fields["repeat"].set("")
            self.choose(
                tab="options",
                variant="stop" if data["stop"] else "standard",
                screen=data.get("language", "ru"),
                from_copy=True,
            )
            state = "enabled" if data["auto"] else "disabled"
            text = (
                self.t("copy_loaded")
                + "\n\n"
                + self.t("previous_auto")
                + "  "
                + diagnostics.VALUES[state][self.lang]
            )
        messagebox.showinfo(self.t("copy_name"), text, parent=self.root)

    def start(self, action):
        # An empty form says nothing about credentials stored on the Q2.
        # Only a read-only check can lead to the fresh-install dialog.
        if action == "install":
            self._start("diagnose", detect=True)
        else:
            self._start(action)

    def _start(self, action, *, detect=False):
        if self.busy:
            return
        f = {name: field.get() for name, field in self.fields.items()}
        host, user, port = (f[k].strip() for k in ("host", "user", "port"))
        try:
            installer.validate(host, user, port, f["password"], f["sudo"])
            settings = installer.settings_for(action, f["timeout"].strip(), f["pin"], f["repeat"])
            if self.from_copy and action == "install" and not f["pin"]:
                raise installer.Problem("need_pin")
        except installer.Problem as error:
            key = str(error)
            self.choose(
                tab="options"
                if key in ("pin_error", "timeout_error", "no_changes", "need_pin")
                else "connect"
            )
            messagebox.showwarning(self.t("title"), self.t(key), parent=self.root)
            return
        startup = False
        if action not in ("diagnose", "hardware"):
            rows = []
            note = ""
            if action == "install":
                rows.append((self.t("variant"), self.t(self.variant)))
                note = self.t(self.variant + "_note")
            if action in ("install", "language"):
                rows.append((self.t("screen_language"), SCREEN_NAMES[self.screen]))
            if settings:
                delay = settings["timeout"]
                value = self.t("seconds").format(delay) if delay else self.t("unchanged")
                rows.append((self.t("delay"), value))
                pin = "pin_later" if action == "install" else "unchanged"
                rows.append(("PIN", self.t("pin_yes" if settings["digest"] else pin)))
            dialog = Confirmation(
                self.root,
                self.t,
                action,
                f"{user}@{host}:{port}",
                rows,
                note,
                has_pin=bool(settings and settings["digest"]),
                boot_choice=self.boot_choice,
            )
            if not dialog.result:
                return
            startup = dialog.startup
            if action == "install":
                self.boot_choice = True if startup else None
            elif action == "update":
                self.boot_choice = startup
        args = (action, host, user, port, f["password"], f["sudo"], self.variant, settings)
        if action in ("prepare", "backup"):
            backup = self.copy_dialog(True)
            if not backup:
                return
            args += (backup,)
        self.report_target = host, user, port
        self.choose(
            tab="report",
            last="detect" if detect else action,
            busy=True,
            result="busy",
            detail="",
            next_step=None,
        )
        screen = self.screen if action in ("install", "language") else None
        threading.Thread(
            target=self.worker,
            args=args,
            kwargs={"screen": screen, "startup": startup},
            daemon=True,
        ).start()
        self.root.after(70, self.poll)

    def trust(self, name, algorithm, fingerprint):
        answer = queue.Queue()
        self.messages.put(("trust", (name, algorithm, fingerprint, answer)))
        return answer.get()

    def guide(self, *step):
        answer = queue.Queue()
        self.messages.put(("guide", (step, answer)))
        return answer.get()

    def worker(self, action, *args, screen=None, startup=False):
        try:
            log = installer.run(
                self.keys,
                self.trust,
                action,
                *args,
                screen=screen,
                startup=startup,
                ask=self.guide if action == "hardware" else None,
            )
            if isinstance(log, installer.ActionResult):
                self.messages.put(log)
            else:
                self.messages.put(("startup_ok" if startup else action + "_ok", log))
        except installer.Problem as error:
            key = str(error)
            if action == "diagnose" and key in ("interrupted", "unconfirmed", "remote"):
                key = "diagnose_unknown"
            if action == "prepare" and key in ("interrupted", "unconfirmed", "remote"):
                key = "prepare_incomplete"
            self.messages.put((key, ""))
        except Exception:
            self.messages.put(("prepare_incomplete" if action == "prepare" else "remote", ""))

    def poll(self):
        try:
            message = self.messages.get_nowait()
        except queue.Empty:
            self.root.after(70, self.poll)
            return
        if isinstance(message, installer.ActionResult):
            key, detail, self.next_step = message
        else:
            key, detail = message
            self.next_step = None
        if key == "guide":
            step, answer = detail
            host, user, port = self.report_target
            result = None
            try:
                result = HardwareStep(self.root, self.t, f"{user}@{host}:{port}", *step).result
            finally:
                answer.put(result)
                self.root.after(70, self.poll)
        elif key == "trust":
            name, algo, fingerprint, answer = detail
            answer.put(
                messagebox.askyesno(
                    "SSH",
                    f"{name}  ·  {algo}\n{fingerprint}\n\n" + self.t("trust"),
                    default="no",
                    parent=self.root,
                )
            )
            self.root.after(70, self.poll)
        else:
            # A cold-state rejection happens before settings are written. Let the
            # owner retry on this target without retyping the form.
            if self.last in ("install", "settings") and key != "cold_ready":
                for field in ("timeout", "pin", "repeat"):
                    self.fields[field].set("")
            if key in ("auth", "changed", "known_hosts"):
                self.fields["password"].set("")
                self.fields["sudo"].set("")
            if key == "sudo_error":
                self.fields["sudo"].set("")
            if key in (
                "disable_boot_ok",
                "boot_off_ok",
                "prepare_ok",
                "remove_ok",
                "rollback_ok",
                "install_ok",
            ):
                self.boot_choice = None
            elif key in ("enable_boot_ok", "startup_ok", "boot_only_ok"):
                self.boot_choice = True
            if key == "prepare_ok" and not messagebox.askyesno(
                self.t("firmware"), self.t("panel_question"), default="no", parent=self.root
            ):
                key = "panel_unconfirmed"
            if key in ("install_ok", "startup_ok", "settings_ok"):
                self.from_copy = False
            self.choose(result=key, detail=detail, busy=False)
            if (
                self.last == "detect"
                and key == "diagnose_ok"
                and self.report_target
                == tuple(self.fields[k].get().strip() for k in ("host", "user", "port"))
                and detail["pin"] == "unset"
                and all(
                    detail[k] == "absent"
                    for k in ("files", "settings", "pending", "guard", "startup")
                )
            ):
                self._start("install")


def main():
    root = tk.Tk()
    if sys.argv[1:2] == ["--self-test"]:
        root.withdraw()
        if sys.argv[2:] and sys.argv[2:] != [installer.VERSION]:
            raise SystemExit(2)
        import tempfile

        import paramiko

        assert paramiko.SSHClient and installer.setup_q2.bundle()
        assert (ROOT / "desktop/on_q2.py").is_file()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fixture.q2lock"
            data = dict(
                timeout=900,
                stop=True,
                auto=False,
                firmware="01.01.02.01",
                kernel="5.10.160",
                python="3.9.4",
                arch="aarch64",
                touch="found",
                display="found",
            )
            recovery.save(path, "self-test fixture", data)
            assert recovery.load(path, "self-test fixture") == data
        wizard = Wizard(root)
        for language in (0, 1):
            for tab in ("connect", "options", "versions", "firmware", "report"):
                wizard.choose(
                    lang=language,
                    screen=("en", "ru")[language],
                    tab=tab,
                    variant="stop",
                    keypad=True,
                )
                root.update_idletasks()
        root.destroy()
        return
    Wizard(root)
    root.mainloop()


if __name__ == "__main__":
    main()
