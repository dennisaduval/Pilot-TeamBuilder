"""Pilot TeamBuilder desktop review. Tk stays on the main thread."""

import argparse
import json
import os
import subprocess
import sys
import tkinter as tk
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from queue import Empty
from threading import Event
from time import monotonic
from tkinter import filedialog, font, messagebox, ttk
from uuid import uuid4

from PIL import Image, ImageTk

from . import __version__
from .desktop_engine import DesktopEngine, LatestWorker
from .inventory_watch import InventoryScanner, apply_inventory, merge_processing_result
from .model import PPI, CompositionSettings
from .production import ProductionEngine
from .production_control import ProductionControl
from .review import (
    JobStore,
    ReviewSession,
    fingerprint,
    import_manifest,
    new_job,
    requested_distribution,
    rows_from_layout,
    select_preview_folder,
    validate_job,
)

NAVY, ROYAL, ORANGE, SKY, CLOUD, INSTRUMENT = (
    "#0B1F3A",
    "#175CD3",
    "#F97316",
    "#38BDF8",
    "#F5F7FA",
    "#111827",
)


def support_dir():
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/VolumePilot/TeamBuilder"
    if sys.platform == "win32":
        return (
            Path(os.environ.get("LOCALAPPDATA", Path.home()))
            / "VolumePilot/TeamBuilder"
        )
    return Path.home() / ".local/share/volumepilot/teambuilder"


def make_demo(folder: Path):
    from .synthetic import athletes, write_sources

    incoming = folder / "Incoming"
    for name, count in (("001_Demo Team", 17), ("002_Small Team", 5)):
        write_sources(incoming / name, athletes(count))
    templates = folder / "Templates/Team"
    templates.mkdir(parents=True, exist_ok=True)
    with Image.new("RGB", (900, 300), NAVY) as image:
        image.save(templates / "Team Background_default.jpg")
    with Image.new("RGBA", (900, 300)) as image:
        image.save(templates / "Team Foreground_default.png")
    job = new_job(incoming, "Synthetic demonstration")
    job["is_demo"] = True
    for team in job["teams"]:
        for entry, person in zip(
            team["manifest"]["athletes"], athletes(len(team["manifest"]["athletes"]))
        ):
            entry["manual_head"] = list(vars(person.head).values())
            entry["capture"].update(
                source_scale=1.0,
                relative_height=person.relative_height,
                geometry_id="synthetic",
                provenance="Synthetic geometry fixture",
            )
    return job


class TeamBuilderApp:
    def __init__(self, root, data_dir: Path | None = None, job: dict | None = None):
        self.root = root
        self.data_dir = data_dir or support_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = JobStore()
        self.session = None
        cache_path = self.data_dir / "detections.sqlite3"
        self.worker = LatestWorker(lambda path=cache_path: DesktopEngine(path))
        self.token = 0
        self.view = None
        self.view_pending = False
        self.selected_id = None
        self.exporting = False
        self.monitoring = False
        self.production_busy = False
        self.production_worker = None
        self.production_worker_identity = None
        self.production_control = ProductionControl()
        self.pending_team_export = None
        self.active_team_export = None
        self.export_after_view = False
        self.production_cancel = Event()
        self.production_snapshot = None
        self.production_next = 0.0
        self.last_production_error = ''
        self.inventory_worker = LatestWorker(InventoryScanner)
        self.inventory_busy = False
        self.inventory_interval = 10.0
        self.inventory_last = float("-inf")
        self.inventory_force = False
        self.inventory_refresh_preview = False
        self.job_generation = 0
        self.saved_fingerprint = None
        self.closed = False
        self.export_destination = None
        self.pending_close = False
        self.team_status = {}
        self.photos = {}
        self.portrait_map = None
        self.panorama_map = None
        self.drag_start = None
        self.recent_paths = []
        self.recent = tk.StringVar(root)
        self.title = tk.StringVar(root, "Choose a team folder to begin")
        self.status = tk.StringVar(
            root, "Choose a folder of athlete PNGs, or a parent folder containing teams."
        )
        self.summary = tk.StringVar(root, "0 teams · 0 exported")
        self.details = tk.StringVar(root, "")
        self.athlete_status = tk.StringVar(
            root, "Select an athlete only when a placement needs correction."
        )
        self.mode = tk.StringVar(root, "Head box")
        self.row_counts = tk.StringVar(root)
        self.target_row = tk.StringVar(root, "1")
        self.values = {
            key: tk.StringVar(root, f"{value * (100 if key in ('group_scale', 'overlap_fraction') else 1):g}")
            for key, value in asdict(CompositionSettings()).items()
        }
        self.loading_form = False
        self.live_timer = None
        self.live_readouts = {}
        self.layout_sliders = {}
        self.athlete_count = tk.StringVar(root, "0")
        self.requested_rows = tk.StringVar(root, "Auto")
        self.distribution = tk.StringVar(root, "—")
        self.settings_scope = tk.StringVar(root, 'Job-wide settings')
        self.center_guides = tk.BooleanVar(root, True)
        self.setup_summary = tk.StringVar(root, "Choose hotfolder → Preview team → Set job defaults → Start when ready")
        self.monitor_caption = tk.StringVar(root, "Start / apply settings")
        self.edit_caption = tk.StringVar(root, 'Edit team')
        self._theme()
        self._build()
        self.root.title(f"Pilot TeamBuilder {__version__} · VolumePilot")
        width = max(1240, min(1520, root.winfo_screenwidth() - 40))
        height = max(760, min(960, root.winfo_screenheight() - 80))
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(1240, 760)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(80, self._drain)
        self.root.after(200, self._production_poll)
        self.root.after(200, self._inventory_poll)
        self._load_recent()
        if job:
            self.set_job(job)

    def _theme(self):
        available = font.families(self.root)
        family = next(
            (
                f
                for f in ("Inter", "Segoe UI", "Helvetica", "DejaVu Sans")
                if f in available
            ),
            "TkDefaultFont",
        )
        self.root.option_add("*Font", (family, 10))
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background=CLOUD)
        style.configure(
            "TLabel", background=CLOUD, foreground=INSTRUMENT, font=(family, 10)
        )
        style.configure("Title.TLabel", font=(family, 18, "bold"))
        style.configure("Sub.TLabel", foreground="#475467", font=(family, 9))
        style.configure("TButton", padding=(10, 6), font=(family, 10))
        style.configure("Primary.TButton", background=ROYAL, foreground="white")
        style.map("Primary.TButton", background=[("active", "#134AAB")])
        style.configure("Export.TButton", background=ORANGE, foreground=NAVY)
        style.map("Export.TButton",
                  background=[("disabled", "#FED7AA"), ("active", "#FB923C")],
                  foreground=[("disabled", NAVY), ("active", NAVY), ("!disabled", NAVY)])
        style.configure(
            "Treeview",
            rowheight=29,
            font=(family, 10),
            background="white",
            fieldbackground="white",
        )
        style.configure("Treeview.Heading", font=(family, 9, "bold"))
        style.map(
            "Treeview",
            background=[("selected", ROYAL)],
            foreground=[("selected", "white")],
        )
        self.family = family

    def _build(self):
        bar = tk.Frame(self.root, bg=NAVY, padx=20, pady=12)
        bar.pack(fill="x")
        tk.Label(
            bar, text="VOLUME", bg=NAVY, fg="white", font=(self.family, 18, "bold")
        ).pack(side="left")
        tk.Label(
            bar, text="PILOT", bg=NAVY, fg=ORANGE, font=(self.family, 18, "bold")
        ).pack(side="left")
        tk.Label(
            bar, text=f"  /  TeamBuilder  {__version__}", bg=NAVY, fg="white", font=(self.family, 15)
        ).pack(side="left", padx=12)
        tk.Label(
            bar,
            text="MORE PHOTOS. LESS CHAOS.",
            bg=NAVY,
            fg=SKY,
            font=(self.family, 10),
        ).pack(side="right")
        actions = ttk.Frame(self.root, padding=(16, 10))
        actions.pack(fill="x")
        ttk.Label(actions, text='Job').pack(side='left', padx=(0, 6))
        self.job_box = ttk.Combobox(actions, textvariable=self.recent, state="readonly", width=20)
        self.job_box.pack(side="left", padx=(0, 8))
        self.job_box.bind("<<ComboboxSelected>>", self._open_recent)
        ttk.Button(actions, text="Choose hotfolder…", style="Primary.TButton",
                   command=self._guard(self.choose_team_folder)).pack(side="left", padx=4)
        self.preview_button = ttk.Button(actions, text="Preview team…", command=self._guard(self.choose_preview_team))
        self.preview_button.pack(side="left", padx=4)
        ttk.Button(actions, text="Job setup…", command=self._guard(self.job_setup)).pack(side="left", padx=4)
        self.monitor_button = ttk.Button(actions, textvariable=self.monitor_caption,
                                        style="Export.TButton", command=self.toggle_monitor)
        self.monitor_button.pack(side="right", padx=(8, 0))
        self.analyze_button = ttk.Button(actions, text="Refresh preview", command=self.refresh_preview)
        self.analyze_button.pack(side="right", padx=4)
        menu_button = ttk.Menubutton(actions, text="Job options ▾")
        menu = tk.Menu(menu_button, tearoff=False)
        for group in ((("New job…", self.new), ("Open saved job…", self.open),
                       ("Save job", self.save), ("Save a copy…", lambda: self.save(True))),
                      (('Open completed folder', self.open_completed_folder),
                       ('Send completed teams (missing deliveries only)', self.send_completed_teams),
                       ('Rebuild all exports (no printing)', self.rebuild_all_exports)),
                      (('Save production report…', self.save_production_report), ('Demo', self.demo))):
            if menu.index('end') is not None:
                menu.add_separator()
            for label, callback in group:
                menu.add_command(label=label, command=self._guard(callback))
        self.job_menu = menu
        menu.add_separator()
        menu.add_command(label='Use job layout for selected team', command=self._team_guard(self.restore_job_layout))
        menu_button.configure(menu=menu)
        menu_button.pack(side="right", padx=4)
        ttk.Label(self.root, textvariable=self.setup_summary, style="Sub.TLabel",
                  wraplength=1200).pack(fill="x", padx=20, pady=(0, 8))
        main = ttk.Panedwindow(self.root, orient="horizontal")
        main.pack(fill="both", expand=True, padx=16)
        self.main = main
        queue = ttk.Frame(main, padding=(0, 8, 10, 0), width=210)
        main.add(queue, weight=0)
        ttk.Label(queue, text="TEAM QUEUE", font=(self.family, 10, "bold")).pack(
            anchor="w", pady=(0, 8)
        )
        self.teams = ttk.Treeview(
            queue,
            columns=("count", "state"),
            show="tree headings",
            selectmode="browse",
            height=20,
        )
        self.teams.heading("#0", text="Team")
        self.teams.heading("count", text="Qty")
        self.teams.heading("state", text="Status")
        self.teams.column("#0", width=128, stretch=True)
        self.teams.column("count", width=32, stretch=False, anchor="center")
        self.teams.column("state", width=75, stretch=False)
        self.teams.pack(fill="both", expand=True)
        self.teams.bind("<<TreeviewSelect>>", self.select_team)
        self.queue_summary_widget = ttk.Label(
            queue, textvariable=self.summary, style="Sub.TLabel", wraplength=185
        )
        self.queue_summary_widget.pack(side='bottom', anchor='w', pady=10, before=self.teams)
        center = ttk.Frame(main, padding=(4, 8, 12, 0))
        main.add(center, weight=4)
        team_header = ttk.Frame(center)
        team_header.grid(row=0, column=0, sticky='ew')
        self.rebuild_button = ttk.Button(team_header, text='Rebuild selected team', command=self._team_guard(self.rebuild_selected))
        self.rebuild_button.pack(side='right')
        self.finished_button = ttk.Button(team_header, text='Open finished JPEG', command=self._guard(self.open_finished_image))
        self.finished_button.pack(side='right', padx=6)
        self.edit_button = ttk.Button(team_header, textvariable=self.edit_caption, command=self.toggle_team_edit)
        self.edit_button.pack(side='right', padx=(0, 6))
        title = ttk.Label(team_header, textvariable=self.title, style='Title.TLabel')
        title.pack(side='left', fill='x', expand=True)
        team_header.bind('<Configure>', lambda e: title.configure(wraplength=max(150, e.width - self.rebuild_button.winfo_reqwidth() - self.finished_button.winfo_reqwidth() - self.edit_button.winfo_reqwidth() - 30)))
        self.canvas = tk.Canvas(
            center, background=INSTRUMENT, highlightthickness=0, height=340
        )
        self.canvas.grid(row=1, column=0, sticky="nsew", pady=(10, 6))
        self.canvas.bind("<Configure>", lambda e: self._draw_panorama())
        self.canvas.bind("<ButtonPress-1>", self._group_press)
        self.canvas.bind("<ButtonRelease-1>", self._group_release)
        ttk.Label(
            center,
            text="26 × 8 in  ·  Artwork 24 × 8 in  ·  Drag a selected athlete in ⅛-inch steps",
            style="Sub.TLabel",
        ).grid(row=2, column=0, sticky="w")
        self.issue_label = ttk.Label(
            center,
            textvariable=self.details,
            foreground="#92400E",
            wraplength=750,
            justify="left",
        )
        self.issue_label.grid(row=3, column=0, sticky="ew", pady=(8, 10))
        self.preview_tabs = ttk.Notebook(center)
        self.preview_tabs.grid(row=4, column=0, sticky="ew", pady=(4, 0))
        center.columnconfigure(0, weight=1)
        center.rowconfigure(1, weight=1, minsize=80)
        layout_page = ttk.Frame(self.preview_tabs, padding=(10, 6))
        athlete_page = ttk.Frame(self.preview_tabs)
        self.preview_tabs.add(layout_page, text="Layout")
        self.preview_tabs.add(athlete_page, text="Sources & issues")
        self._layout_controls(layout_page)
        self.athletes = ttk.Treeview(
            athlete_page,
            columns=("file", "row", "status"),
            show="headings",
            height=7,
            selectmode="browse",
        )
        for key, label, width in (
            ("file", "Source image", 340),
            ("row", "Row", 45),
            ("status", "Review", 160),
        ):
            self.athletes.heading(key, text=label)
            self.athletes.column(key, width=width, stretch=key == "file")
        self.athletes.pack(fill="both", expand=True)
        self.athletes.bind("<<TreeviewSelect>>", self.select_athlete)
        self.tabs = ttk.Notebook(main, width=300)
        self._composition_tab()
        self._athlete_tab()
        footer = ttk.Frame(self.root, padding=(16, 10))
        footer.pack(side="bottom", fill="x", before=main)
        self.export_button = ttk.Button(
            footer,
            text="Export selected team",
            style="Export.TButton",
            command=self.export,
            state="disabled",
        )
        self.export_button.pack(side="right", padx=(12, 0))
        self.progress = ttk.Progressbar(footer, mode="indeterminate", length=110)
        self.progress.pack(side="left", padx=(0, 12))
        status_label = ttk.Label(footer, textvariable=self.status, wraplength=700)
        status_label.pack(side="left", fill="x", expand=True)
        footer.bind(
            "<Configure>",
            lambda e: status_label.configure(
                wraplength=max(
                    200,
                    e.width
                    - self.export_button.winfo_reqwidth()
                    - self.progress.winfo_reqwidth()
                    - 80,
                )
            ),
        )

    def _scroll_tab(self, name):
        host = ttk.Frame(self.tabs)
        self.tabs.add(host, text=name)
        surface = tk.Canvas(host, bg=CLOUD, highlightthickness=0, width=300)
        scroll = ttk.Scrollbar(host, command=surface.yview)
        scroll.pack(side="right", fill="y")
        surface.pack(side="left", fill="both", expand=True)
        surface.configure(yscrollcommand=scroll.set)
        page = ttk.Frame(surface, padding=10)
        item = surface.create_window(0, 0, anchor="nw", window=page)
        page.bind(
            "<Configure>", lambda e: surface.configure(scrollregion=surface.bbox("all"))
        )
        surface.bind(
            "<Configure>", lambda e: surface.itemconfigure(item, width=e.width)
        )
        return page

    def _layout_controls(self, page):
        counts = ttk.Frame(page)
        counts.pack(fill="x", pady=(0, 5))
        ttk.Label(counts, text="Athletes").pack(side="left")
        ttk.Label(counts, textvariable=self.athlete_count, width=5).pack(side="left", padx=8)
        ttk.Label(counts, text="Requested rows").pack(side="left")
        self.rows_picker = ttk.Combobox(
            counts, textvariable=self.requested_rows, values=("Auto",),
            state="readonly", width=5,
        )
        self.rows_picker.pack(side="left", padx=8)
        self.rows_picker.bind("<<ComboboxSelected>>", lambda event: self._guard(self.apply_requested_rows)())
        self.reference_button = ttk.Button(counts, text='Use selected team as job reference',
                                           command=self._guard(self.reset_job_reference))
        self.reference_button.pack(side='left', padx=10)
        ttk.Label(counts, textvariable=self.distribution).pack(side="right")
        ttk.Label(page, text="Row distribution: back to front · Auto follows the row CSV",
                  style="Sub.TLabel").pack(anchor="w", pady=(0, 4))
        slider_grid = ttk.Frame(page)
        slider_grid.pack(fill="x")
        slider_grid.columnconfigure(0, weight=1, uniform="sliders")
        slider_grid.columnconfigure(1, weight=1, uniform="sliders")
        for index, (key, label, low, high, step, suffix) in enumerate((
            ("row_separation_heads", "Vertical row spacing", 0.5, 3.0, 0.125, " heads"),
            ("v_step_in", "Hero step per athlete", 0.0, 0.25, 0.025, " in"),
            ("head_spacing_ratio", "Head spacing", 0.8, 4, 0.05, " widths"),
            ("group_scale", "Job athlete size", 25, 300, 1, "%"),
            ("overlap_fraction", "Upper-body overlap", 0, 50, 1, "%"),
            ("y_offset_in", "Team up / down", -4, 4, 0.125, " in"),
            ("x_offset_in", "Team left / right", -4, 4, 0.125, " in"),
        )):
            row = ttk.Frame(slider_grid)
            row.grid(row=index // 2, column=index % 2, sticky="ew", pady=3, padx=(0, 8) if index % 2 == 0 else (8, 0))
            ttk.Label(row, text=label, width=18).pack(side="left")
            readout = tk.StringVar(self.root)
            self.live_readouts[key] = (readout, suffix)
            ttk.Label(row, textvariable=readout, width=9, anchor="e").pack(side="right")
            slider = ttk.Scale(
                row, from_=low, to=high, variable=self.values[key],
                command=lambda value, k=key, s=step: self._live_change(k, value, s),
            )
            self.layout_sliders[key] = slider
            slider.pack(side="left", fill="x", expand=True, padx=10)
        framing = ttk.Frame(page)
        framing.pack(fill="x", pady=(4, 0))
        ttk.Label(framing, text="Shared head grid • staggered rows • 100% = largest safe multi-row fit", style="Sub.TLabel").pack(side="left")
        ttk.Checkbutton(framing, text="Center guides", variable=self.center_guides,
                        command=self._draw_panorama).pack(side="right")
        tools = self.layout_tools = ttk.Frame(page)
        tools.pack(fill="x", pady=(8, 0))
        ttk.Label(tools, textvariable=self.settings_scope, style="Sub.TLabel").pack(side="left")
        ttk.Button(tools, text="Reset placement", command=self._team_guard(self.reset_placement)).pack(side="right", padx=5)
        ttk.Button(tools, text="Reset automatic fit", command=self._team_guard(self.fit_largest)).pack(side="right", padx=5)
        ttk.Button(tools, text="Fix a detection / placement…", command=self.show_review).pack(side="right")
        self._refresh_readouts()

    def _refresh_readouts(self):
        for key, (readout, suffix) in self.live_readouts.items():
            try:
                readout.set(f"{float(self.values[key].get()):g}{suffix}")
            except ValueError:
                readout.set("—")

    def _live_change(self, key, value, step):
        if self.loading_form or not self._team_editable():
            return
        self.values[key].set(f"{round(float(value) / step) * step:.3f}")
        self._refresh_readouts()
        if not self.session:
            return
        self.token += 1  # Pending edits invalidate in-flight preview results immediately.
        if self.live_timer is not None:
            self.root.after_cancel(self.live_timer)
        self.export_button.state(["disabled"])
        self.live_timer = self.root.after(180, self._team_guard(self._flush_live))

    def _flush_live(self):
        if self.live_timer is None:
            return False
        self.root.after_cancel(self.live_timer)
        self.live_timer = None
        self.apply_settings()
        return True

    def _sync_rows(self, counts=None):
        if not self.session or not self.session.job["teams"]:
            return
        active = sum(not e.get("excluded", False) for e in self.session.manifest["athletes"])
        self.athlete_count.set(str(active))
        minimum = max(1, (active + 15) // 16)
        self.rows_picker.configure(values=("Auto", *map(str, range(minimum, active + 1))))
        self.requested_rows.set(str(self.session.team.get("requested_rows", "Auto")))
        if counts is None and active:
            manual = self.session.manifest.get("corrections", {}).get("rows")
            if manual:
                counts = tuple(map(len, manual))
            else:
                from .rows import RowTable
                table = RowTable.load(
                    Path(self.session.job["row_csv"]) if self.session.job["row_csv"]
                    else Path(__file__).parent / "data/row_counts.csv"
                )
                counts = requested_distribution(
                    active, self.session.team.get("requested_rows"), table.for_count(active)
                )
        self.distribution.set(" / ".join(map(str, counts)) if counts else "—")

    def apply_requested_rows(self, event=None):
        if not self.session or not self.session.job["teams"] or not self._team_editable():
            return
        self._flush_live()
        value = self.requested_rows.get()
        try:
            self.session.request_rows(None if value == "Auto" else int(value))
        finally:
            self._sync_rows()
        self._load_team()

    def _composition_tab(self):
        page = self._scroll_tab("Advanced")
        fields = (
            ("head_spacing_ratio", "Head spacing (face widths)", 0.05),
            ("row_separation_heads", "Row separation (heads)", 0.125),
            ("v_step_in", "V step (in)", 0.025),
            ("v_max_drop_in", "V edge limit (in)", 0.125),
            ("group_scale", "Group size (%)", 5),
            ("x_offset_in", "Group X (in)", 0.125),
            ("y_offset_in", "Group Y (in)", 0.125),
            ("left_in", "Area left (in)", 0.125),
            ("top_in", "Area top (in)", 0.125),
            ("width_in", "Area width (in)", 0.125),
            ("height_in", "Area height (in)", 0.125),
            ("foreground_line_in", "Foreground cover line (in)\n0 = box bottom", 0.125),
        )
        for row, (key, label, step) in enumerate(fields):
            ttk.Label(page, text=label).grid(row=row, column=0, sticky="w", pady=4)
            variable = self.values[key]
            spin = ttk.Spinbox(
                page,
                textvariable=variable,
                from_=-100,
                to=300 if key == "group_scale" else 100,
                increment=step,
                width=8,
                command=self._team_guard(self.apply_settings),
            )
            spin.grid(row=row, column=1, sticky="e", padx=(8, 0))
            spin.bind("<Return>", lambda e: self._team_guard(self.apply_settings)())
        ttk.Button(
            page, text="Apply composition", command=self._team_guard(self.apply_settings)
        ).grid(row=len(fields), column=0, columnspan=2, sticky="ew", pady=(10, 18))
        ttk.Label(page, text="Rows · back to front").grid(
            row=len(fields) + 1, column=0, columnspan=2, sticky="w"
        )
        ttk.Entry(page, textvariable=self.row_counts, width=15).grid(
            row=len(fields) + 2, column=0, sticky="ew", pady=6
        )
        ttk.Button(page, text="Apply rows", command=self._team_guard(self.apply_rows)).grid(
            row=len(fields) + 2, column=1, padx=(6, 0)
        )
        ttk.Button(
            page, text="Use automatic rows", command=self._team_guard(self.auto_rows)
        ).grid(row=len(fields) + 3, column=0, columnspan=2, sticky="ew")
        ttk.Button(
            page,
            text="Use original player-photo size",
            command=self._guard(self.confirm_scale),
        ).grid(row=len(fields) + 4, column=0, columnspan=2, sticky="ew", pady=(22, 6))
        ttk.Label(
            page,
            text="This refers to player PNGs, not templates. Use original photo size to sort heights automatically; individual height measurements are optional.",
            style="Sub.TLabel",
            wraplength=265,
        ).grid(row=len(fields) + 5, column=0, columnspan=2, sticky="w")
        page.columnconfigure(0, weight=1)

    def _athlete_tab(self):
        page = self._scroll_tab("Athlete")
        self.portrait = tk.Canvas(page, bg="#D8DDE4", height=340, highlightthickness=0)
        self.portrait.pack(fill="x")
        self.portrait.bind("<Configure>", lambda e: self._draw_portrait())
        self.portrait.bind("<ButtonPress-1>", self._portrait_press)
        self.portrait.bind("<B1-Motion>", self._portrait_motion)
        self.portrait.bind("<ButtonRelease-1>", self._portrait_release)
        modes = self.head_modes = ttk.Frame(page)
        modes.pack(fill="x", pady=6)
        for mode in ("Head box", "Height top", "Feet"):
            ttk.Radiobutton(modes, text=mode, value=mode, variable=self.mode).pack(
                side="left", padx=(0, 7)
            )
        self.head_help = ttk.Label(page,
            text="Drag a corrected head box if needed. Height/feet markers are optional overrides.",
            style="Sub.TLabel", wraplength=275)
        self.head_help.pack(anchor="w", pady=(0, 7))
        self.confirm_head_button = ttk.Button(page, text="Confirm shown head box", command=self._team_guard(self.confirm_head))
        self.confirm_head_button.pack(fill="x")
        controls = ttk.Frame(page)
        controls.pack(fill="x", pady=6)
        for text_, action in (
            ("←", lambda: self.move_slot(-1)),
            ("→", lambda: self.move_slot(1)),
            ("Taller", lambda: self.rank(True)),
            ("Shorter", lambda: self.rank(False)),
        ):
            ttk.Button(controls, text=text_, command=self._team_guard(action), width=6).pack(
                side="left", padx=(0, 3)
            )
        rows = ttk.Frame(page)
        rows.pack(fill="x", pady=(0, 6))
        ttk.Label(rows, text="Move to row").pack(side="left")
        ttk.Spinbox(rows, textvariable=self.target_row, from_=1, to=100, width=4).pack(
            side="left", padx=6
        )
        ttk.Button(rows, text="Move", command=self._team_guard(self.move_row)).pack(
            side="left"
        )
        self.exclude_button = ttk.Button(page, text="Exclude / restore athlete", command=self.exclude)
        self.exclude_button.pack(fill="x")
        ttk.Label(
            page, textvariable=self.athlete_status, wraplength=275, justify="left"
        ).pack(anchor="w", pady=10)

    def reset_placement(self):
        if not self.session or not self.session.job["teams"]:
            return
        if not self._team_editing():
            self.stop_monitor()
        self.session.manifest.setdefault("corrections", {})["offsets_in"] = {}
        self.session.settings({"x_offset_in": 0.0, "y_offset_in": 0.0})
        self.session.touch()
        self._load_team()
        self._autosave()

    def fit_largest(self):
        if not self.session or not self.session.job["teams"]:
            return
        if not self._team_editing():
            self.stop_monitor()
        job = self.session.job
        if not self._team_editing():
            job["base_scale"] = None
        self.session.settings({"group_scale": 1.0})
        self._load_team()
        self._autosave()

    def show_review(self):
        if str(self.tabs) not in self.main.panes():
            self.main.add(self.tabs, weight=0)
        self.tabs.select(1)
        self.preview_tabs.select(1)

    def _update_setup_summary(self):
        if not self.session:
            return
        job = self.session.job
        templates = self.view.template_names if self.view else ""
        rows = Path(job["row_csv"]).name if job.get("row_csv") else "Built-in team row CSV"
        preview = Path(job["preview_team_source"]).name if job.get("preview_team_source") else "Choose a preview team"
        self.setup_summary.set(f"Incoming: {job['incoming']}  ·  Preview: {preview}  ·  {rows}\nTemplates: {templates or job['templates']}  ·  Settings apply to the whole job")
        if job.get('composition_reference'):
            self.setup_summary.set(self.setup_summary.get() + '  ·  Job sizing reference: ' + job['composition_reference']['team_name'])
        self.setup_summary.set(self.setup_summary.get() + '\nCompleted panoramas: ' + job['output'])
        folders = job.get('delivery_folders')
        if folders:
            self.setup_summary.set(self.setup_summary.get() + '  ·  Upload: ' + (folders['upload'] or 'off')
                                   + '  ·  Samples: ' + (folders['samples'] or 'off'))
        else:
            self.setup_summary.set(self.setup_summary.get() + f"  ·  Delivery folders: {len(job.get('routes', []))}")

    def _autosave(self):
        if not self.session:
            return
        digest = fingerprint(self.session.job)
        if digest == self.saved_fingerprint:
            self.session.dirty = False
            return
        if self.store.path is None:
            path = self.data_dir / "Jobs" / (uuid4().hex + ".json")
            self.store.save(self.session.job, path)
        else:
            self.store.save(self.session.job)
        self.saved_fingerprint = digest
        self.session.dirty = False
        self._remember()

    def job_setup(self):
        if not self.session:
            self.choose_team_folder()
        if not self.session:
            return
        self.stop_monitor()
        self._flush_live()
        job = self.session.job
        dialog = tk.Toplevel(self.root)
        dialog.title(f"TeamBuilder {__version__} · Job setup")
        dialog.transient(self.root)
        page = ttk.Frame(dialog, padding=20)
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="Set up a preview. Start production when ready.", style="Title.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 14))
        variables = {}
        fields = (
            ("incoming", "Incoming hotfolder", False),
            ("preview_team_source", "Preview team folder", False),
            ("templates", "Templates folder", False),
            ("background", "Default background JPG", True),
            ("foreground", "Default foreground PNG", True),
            ("row_csv", "Team row CSV (blank = built-in)", True),
            ("output", "Completed panoramas", False),
            ("upload", "Upload folder (optional)", False),
            ("samples", "Sample-print folder (optional)", False),
        )
        routes = job.get("routes", [])
        for index, (key, label, is_file) in enumerate(fields, 1):
            default = (job.get('delivery_folders', {}).get(key, (routes[0] if routes else '') if key == 'upload' else (routes[1] if len(routes) > 1 else ''))
                       if key in ('upload', 'samples') else job.get(key, ''))
            variable = variables[key] = tk.StringVar(dialog, default)
            ttk.Label(page, text=label).grid(row=index, column=0, sticky="w", pady=5)
            ttk.Entry(page, textvariable=variable, width=56).grid(row=index, column=1, sticky="ew", padx=10)
            def browse(k=key, file=is_file):
                if file:
                    types = [("CSV", "*.csv")] if k == "row_csv" else ([("JPEG", "*.jpg *.jpeg")] if k == "background" else [("PNG", "*.png")])
                    chosen = filedialog.askopenfilename(parent=dialog, title="Select " + k.replace("_", " "), filetypes=types)
                else:
                    chosen = filedialog.askdirectory(parent=dialog, title="Select " + k.replace("_", " "))
                if chosen:
                    variables[k].set(chosen)
                    if k == "templates":
                        variables["background"].set("")
                        variables["foreground"].set("")
                        try:
                            from .templates import catalog
                            pair = catalog(Path(chosen)).get("default", {})
                            for role in ("background", "foreground"):
                                if role in pair:
                                    variables[role].set(str(pair[role]))
                        except (OSError, ValueError) as error:
                            feedback.set(str(error))
            ttk.Button(page, text="Choose…", command=browse).grid(row=index, column=2)
        feedback = tk.StringVar(dialog)
        ttk.Label(page, text="Defaults: Team Background_default.jpg + Team Foreground_default.png\nColors: _Orange / _Aqua / _Green on player files and matching template pairs.\nTemplates: 24 × 8 or 26 × 8; the app creates the separate 2-inch name strip.", style="Sub.TLabel", wraplength=760).grid(row=10, column=0, columnspan=3, sticky="w", pady=10)
        retained = tk.BooleanVar(dialog, job.get("retained_capture", True))
        marker = tk.BooleanVar(dialog, job.get("require_ready", False))
        relaxed = tk.BooleanVar(dialog, job.get("relaxed_detection", True))
        hybrid = tk.BooleanVar(dialog, bool(job.get("job_settings", {}).get("hybrid_placement", 1)))
        large = tk.BooleanVar(dialog, job.get('large_team_style', {}).get('enabled', True))
        quiet = tk.StringVar(dialog, str(job.get("settle_seconds", 20)))
        ttk.Checkbutton(page, text="Player PNGs keep their original size (automatic height sorting; not template dimensions)", variable=retained).grid(row=11, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Checkbutton(page, text="Face-centered spacing with automatic silhouette fallback (recommended)", variable=hybrid).grid(row=12, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Checkbutton(page, text="Use separate spacing defaults for teams with three or more rows", variable=large).grid(row=13, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Checkbutton(page, text="Require team.ready file after copying (strongest transfer protection)", variable=marker).grid(row=14, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Label(page, text="Wait after last folder change (seconds)").grid(row=15, column=0, sticky="w")
        ttk.Spinbox(page, textvariable=quiet, from_=2, to=3600, increment=1, width=8).grid(row=15, column=1, sticky="w", padx=10)
        ttk.Label(page, text="Preview a small team and a large team to set their spacing. Normal processing sends upload/sample copies. Export-only rebuilds skip both folders.", style="Sub.TLabel", wraplength=750).grid(row=16, column=0, columnspan=3, sticky="w", pady=8)
        ttk.Label(page, textvariable=feedback, foreground="#92400E", wraplength=750).grid(row=17, column=0, columnspan=3, sticky="w")
        def save_setup():
            try:
                candidate = deepcopy(job)
                for key in ("incoming", "templates", "background", "foreground", "row_csv", "output"):
                    candidate[key] = variables[key].get().strip()
                if Path(candidate["incoming"]).resolve() != Path(job["incoming"]).resolve():
                    raise ValueError("Choose a different hotfolder from the main screen to start another job.")
                candidate["routes"] = list(dict.fromkeys(variables[k].get().strip() for k in ("upload", "samples") if variables[k].get().strip()))
                candidate['delivery_folders'] = {k: variables[k].get().strip() for k in ('upload', 'samples')}
                candidate["retained_capture"] = retained.get()
                candidate["relaxed_detection"] = relaxed.get()
                candidate.setdefault("job_settings", {})["transparency_mode"] = 1.0
                candidate["job_settings"]["hybrid_placement"] = float(hybrid.get())
                from .styles import default_large_style
                candidate.setdefault('large_team_style', default_large_style())['enabled'] = large.get()
                candidate["require_ready"] = marker.get()
                candidate["settle_seconds"] = float(quiet.get())
                from .rows import RowTable
                if candidate["row_csv"]:
                    RowTable.load(Path(candidate["row_csv"]))
                from .templates import catalog
                if bool(candidate["background"]) != bool(candidate["foreground"]):
                    raise ValueError("Select both default files, or leave both blank to use automatic discovery.")
                if candidate["background"]:
                    from .rendering import TemplateCache
                    cache = TemplateCache()
                    try:
                        cache.load(Path(candidate["background"]), False, (900, 300))
                        cache.load(Path(candidate["foreground"]), True, (900, 300))
                    finally:
                        cache.close()
                else:
                    pairs = catalog(Path(candidate["templates"]))
                    if not any(set(pair) == {"background", "foreground"} for pair in pairs.values()):
                        raise ValueError("No complete template pairs found. Select the default files above or use the naming examples.")
                for team in candidate["teams"]:
                    team["templates"] = ""
                if variables["preview_team_source"].get().strip():
                    candidate = select_preview_folder(candidate, Path(variables["preview_team_source"].get().strip()))
                validate_job(candidate, Path.cwd(), for_production=True)
                dialog.destroy()
                self.set_job(candidate)
                self._autosave()
                self.status.set("Preview setup saved. Adjust the job defaults, then start automatic processing when ready.")
            except (ValueError, OSError) as error:
                feedback.set(str(error))
        buttons = ttk.Frame(page)
        buttons.grid(row=18, column=0, columnspan=3, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="left", padx=8)
        ttk.Button(buttons, text="Save & preview", style="Primary.TButton", command=save_setup).pack(side="left")
        page.columnconfigure(1, weight=1)
        dialog.grab_set()

    def stop_monitor(self):
        self.monitoring = False
        self.production_cancel.set()
        self.monitor_caption.set("Start / apply settings")
        self._sync_edit_controls()

    def _team_editing(self):
        return bool(self.session and self.session.job['teams'] and self.session.team.get('edit_hold'))

    def _team_editable(self):
        return bool(self.session and self.session.job['teams'] and not self.exporting
                    and (self._team_editing() or not self.monitoring and not self.production_busy))

    def _sync_edit_controls(self):
        editable = self._team_editable()
        for slider in self.layout_sliders.values():
            slider.state(['!disabled'] if editable else ['disabled'])
        self.rows_picker.configure(state='readonly' if editable else 'disabled')
        self.edit_caption.set('Finish editing' if self._team_editing() else 'Edit team')
        self.edit_button.state(['disabled'] if self.exporting else ['!disabled'])
        self.rebuild_button.state(['disabled'] if self.exporting else ['!disabled'])
        if self.session and self.session.job['teams']:
            from .styles import large_style_applies
            self.settings_scope.set('Editing this team' if self._team_editing() else 'Team layout overrides'
                                    if self.session.team.get('settings_override') else
                                    '3+ row layout defaults' if large_style_applies(self.session.job, self.session.team)
                                    else 'Job defaults (1–2 rows)')
        valid = bool(not self.exporting and not self.view_pending and self.view and self.view.analysis.layout and self.view.templates_ready
                     and self.live_timer is None and not any('outside athlete placement area' in i for i in self.view.analysis.layout.issues))
        self.export_button.state(['!disabled'] if valid else ['disabled'])

    def _begin_team_edit(self):
        if not self.session or not self.session.job['teams'] or self.exporting:
            return
        source = self.session.manifest['source_folder']
        token = self.session.team.get('edit_hold')
        if not token:
            token = self.production_control.hold(source)
            self.session.team['edit_hold'] = token
            self.session.touch()
            self._autosave()
        elif self.production_control.state(source)[1] != token:
            self.production_control.hold(source, token)
        self._sync_edit_controls()
        self._update_queue()

    def toggle_team_edit(self):
        if not self.session or not self.session.job['teams'] or self.exporting:
            return
        if self._team_editing():
            self._flush_live()
            token = self.session.team.pop('edit_hold')
            self.session.team.pop('edited_completed', None)
            self.session.team['apply_team_settings'] = True
            self.production_control.release(self.session.manifest['source_folder'], token)
            self.session.touch()
            self._autosave()
            self._sync_edit_controls()
            self._update_queue()
            self.production_next = 0
            self.status.set('Team released. Automatic processing will apply its corrections.' if self.monitoring else 'Team edits saved. Export this team or Start / apply settings when ready.')
        else:
            self._flush_live()
            self._begin_team_edit()
            self.status.set('Editing selected team only. Other teams continue; Export replaces its JPEG, or Finish editing returns it to the queue.')

    def _team_guard(self, callback):
        def guarded():
            if self.exporting:
                return
            try:
                if self.monitoring or self.production_busy:
                    self._begin_team_edit()
                callback()
                self._sync_edit_controls()
            except (ValueError, OSError, KeyError, StopIteration) as error:
                self.status.set(str(error))
        return guarded

    def restore_job_layout(self):
        if self.session and self.session.job['teams']:
            self.session.team.pop('settings_override', None)
            self.session.touch()
            self._autosave()
            self._load_team()

    def _ensure_production_worker(self):
        identity = fingerprint(str(Path(self.session.job['incoming']).resolve()))[:24]
        if self.production_worker is None or self.production_worker_identity != identity or self.production_worker.stopped:
            if self.production_worker:
                self.production_worker.close()
            state_dir = self.data_dir / 'Production' / identity
            self.production_worker = LatestWorker(lambda path=state_dir: ProductionEngine(path))
            self.production_worker_identity = identity

    def toggle_monitor(self):
        if self.monitoring:
            self.stop_monitor()
            self.status.set("Paused. Finishing the current team." if self.production_busy else "Automatic processing paused.")
            return
        if not self.session:
            self.status.set("Choose an incoming hotfolder, then open Job setup.")
            return
        if self.production_busy:
            self.status.set("Finishing the current team before restarting.")
            return
        try:
            validate_job(self.session.job, Path.cwd(), for_production=True)
            self._flush_live()
            self.session.job['apply_current_settings'] = not self.session.job.pop('delivery_only_start', False)
            self._autosave()
            # A worker is scoped to one incoming job and owns its durable ledger.
            self._ensure_production_worker()
            self.production_cancel = Event()
            self.monitoring = True
            self.production_next = 0.0
            self._sync_edit_controls()
            self.monitor_caption.set("Pause automatic processing")
            self.status.set("Watching hotfolder. Applying saved settings to new and outdated teams; unchanged exports are kept.")
        except (OSError, ValueError) as error:
            self.status.set(str(error))

    def open_finished_image(self):
        if not self.session or not self.session.job["teams"]:
            return
        production = self.session.team.get("production", {})
        path = Path(production.get("master") or production.get("output") or "")
        if not path.is_file():
            self.status.set("No finished image is available for this team yet.")
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        elif sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.Popen(["xdg-open", str(path)])

    def open_completed_folder(self):
        if self.session:
            path = Path(self.session.job['output'])
            path.mkdir(parents=True, exist_ok=True)
            if sys.platform == 'darwin':
                subprocess.Popen(['open', str(path)])
            elif sys.platform == 'win32':
                os.startfile(path)
            else:
                subprocess.Popen(['xdg-open', str(path)])

    def reset_job_reference(self):
        if self.session and self.session.job['teams']:
            self.stop_monitor()
            self._flush_live()
            self.session.job['preview_team_source'] = self.session.manifest['source_folder']
            self.session.job['composition_reference'] = None
            self.session.touch()
            self._autosave()
            self.request_view()

    def save_production_report(self):
        if self.session:
            from .diagnostics import save_report
            target = filedialog.asksaveasfilename(parent=self.root, title='Save image-free production report',
                                                  defaultextension='.zip', initialfile='TeamBuilder-production-report.zip',
                                                  filetypes=[('ZIP report', '*.zip')])
            if target:
                save_report(self.session.job, self.data_dir, Path(target),
                            runtime={'ui_status': self.status.get(), 'last_production_error': self.last_production_error,
                                     'monitoring': self.monitoring, 'production_busy': self.production_busy})
                self.status.set('Saved production report: ' + target)

    def rebuild_selected(self):
        if not self.session or not self.session.job["teams"]:
            return
        self._begin_team_edit()
        self._flush_live()
        self.session.team["rebuild_nonce"] = uuid4().hex
        self.session.team.pop("edited_completed", None)
        self.session.team.pop('archive_only_nonce', None)
        self.session.team.pop('delivery_request', None)
        self.session.touch()
        self._autosave()
        self.request_view()
        self.status.set('Team preview rebuilt. Export selected team replaces its existing JPEG; other teams can continue processing.')

    def rebuild_all_exports(self):
        if self.session and self.session.job['teams']:
            from .review import prepare_export_rebuild
            self.stop_monitor()
            self._flush_live()
            self.session.job = prepare_export_rebuild(self.session.job)
            self.session.touch()
            self._autosave()
            self._update_setup_summary()
            self._update_queue()
            self.request_view()
            self.status.set('All teams queued in a new Completed batch. Start automatic processing; uploads/printing will not be resent.')

    def send_completed_teams(self):
        if self.session:
            from .review import prepare_completed_delivery
            self.stop_monitor()
            self._flush_live()
            self.session.job = prepare_completed_delivery(self.session.job)
            self.session.touch()
            self._autosave()
            self._update_setup_summary()
            self.status.set('Finished JPEGs queued for missing upload/sample deliveries. Start processing when ready. Edited previews must be rebuilt first; consumed prints are not resent.')

    def _update_queue(self):
        job = self.session.job
        ids = {str(i) for i in range(len(job["teams"]))}
        for item in self.teams.get_children():
            if item not in ids:
                self.teams.delete(item)
        for i, team in enumerate(job["teams"]):
            state = "Preview only" if team.get("preview_only") else team.get("production", {}).get("state", "Queued")
            if team.get('edit_hold'):
                state = 'Editing'
            if state == 'Completed' and team.get('production', {}).get('preview_pending'):
                state = 'Settings pending'
            count = sum(not e.get("excluded", False) for e in team["manifest"]["athletes"])
            values = (count, state)
            if self.teams.exists(str(i)):
                self.teams.item(str(i), text=team["manifest"]["team_name"], values=values)
            else:
                self.teams.insert("", "end", iid=str(i), text=team["manifest"]["team_name"], values=values)
        if job["teams"]:
            self.teams.selection_set(str(job["selected_team"]))
        done = sum((t.get('production', {}).get('state') == 'Completed' if t.get('production') else bool(t['exports']))
                   and not t.get('production', {}).get('preview_pending') and not t.get('edit_hold') for t in job['teams'])
        held = sum(t.get("production", {}).get("state") in {"Needs attention", "Retry needed", "Retry pending", 'Export blocked', 'Delivery pending'} for t in job["teams"])
        count = sum(not t.get("preview_only") for t in job["teams"])
        self.summary.set(f"{count} teams · {done} complete · {held} need attention")
        return done, held

    def _accept_job_update(self, updated):
        old = self.session.job
        def selected_state(job):
            if not job["teams"]:
                return None
            team = job["teams"][job["selected_team"]]
            return (team["manifest"], team.get("inventory_version"), job.get("capture_canvas"), job.get("base_scale"), job.get('composition_reference'))
        previous = deepcopy(selected_state(old))
        self.session.job = updated
        self.session.touch()
        self._autosave()
        self._update_setup_summary()
        done, held = self._update_queue()
        if not updated["teams"]:
            self.selected_id = None
            self.athletes.delete(*self.athletes.get_children())
            self._clear_view()
            self.title.set("Waiting for team folders")
        elif previous != selected_state(updated) or not self.view:
            self._load_team()
        else:
            self._fill_lists()  # Clear a recovered team's old error immediately.
        return done, held

    def refresh_preview(self):
        self.inventory_force = True
        self.inventory_refresh_preview = True
        self.inventory_last = float("-inf")
        self.status.set("Checking folders and updating the selected team…")

    def _inventory_poll(self):
        if self.closed:
            return
        try:
            while True:
                token, result, error = self.inventory_worker.results.get_nowait()
                self.inventory_busy = False
                if not self.session or token != self.job_generation:
                    continue
                if error:
                    self.status.set("Folder check: " + error)
                elif result and not self.exporting:
                    self._flush_live()  # Commit pending sliders before a metadata refresh reloads the form.
                    latest = apply_inventory(self.session.job, result)
                    self._accept_job_update(latest)
                    if self.monitoring and any(t.get('production', {}).get('state') == 'Queued' for t in latest['teams']):
                        self.production_next = 0.0
                    if self.inventory_refresh_preview and latest["teams"]:
                        self.inventory_refresh_preview = False
                        self.request_view(True)
        except Empty:
            pass
        except (OSError, ValueError) as error:
            self.status.set("Folder check: " + str(error))
        if self.session and not self.inventory_busy and not self.exporting and (self.inventory_force or monotonic() - self.inventory_last >= self.inventory_interval):
            root = self.session.job["incoming"]
            previews = tuple(t["manifest"]["source_folder"] for t in self.session.job["teams"] if t.get("preview_only"))
            self.inventory_busy = True
            self.inventory_force = False
            self.inventory_last = monotonic()
            self.inventory_worker.submit(self.job_generation, lambda scanner, root=root, previews=previews: scanner.scan(root, previews))
        self.root.after(200, self._inventory_poll)

    def _production_poll(self):
        if self.closed:
            return
        if self.production_worker:
            try:
                while True:
                    token, result, error = self.production_worker.results.get_nowait()
                    manual = self.active_team_export if isinstance(token, tuple) and token[0] == 'team_export' else None
                    self.production_busy = False
                    if manual:
                        self.exporting = False
                        self.active_team_export = None
                        self.progress.stop()
                    if error:
                        self.last_production_error = error
                        if manual:
                            self.status.set('Team export failed; edits are retained: ' + error)
                        else:
                            self.stop_monitor()
                            self.status.set("Automatic processing paused: " + error)
                    elif result and self.session:
                        updated = merge_processing_result(self.session.job, result, manual['snapshot'] if manual else self.production_snapshot or self.session.job,
                                                          editor_source=manual['source'] if manual else None,
                                                          editor_token=manual['editor'] if manual else None)
                        done, held = self._accept_job_update(updated)
                        if manual:
                            source = manual['source']
                            team = next((t for t in self.session.job['teams'] if t['manifest']['source_folder'] == source), None)
                            status = result['statuses'].get(source, {})
                            path = Path(status.get('published_output', ''))
                            if team and status.get('state') in {'Completed', 'Delivery pending', 'Delivery queued'} and path.is_file():
                                self.export_destination = path
                                team['exports'] = [e for e in team['exports'] if e.get('file') != str(path)]
                                team['exports'].append({'file': str(path), 'result': {'size': [7800, 2400], 'ppi': 300, 'sha256': status.get('sha256')}})
                                if team.get('edit_hold') == manual['editor']:
                                    team.pop('edit_hold', None)
                                    team.pop('edited_completed', None)
                                    self.production_control.release(source, manual['editor'])
                                self.session.touch()
                                self._autosave()
                                self._update_queue()
                                self.status.set('Updated existing team JPEG: ' + str(path) +
                                                (' · delivery will retry automatically' if status.get('state') != 'Completed' else ''))
                            else:
                                self.status.set('Team export needs attention: ' + (status.get('message') or status.get('state', 'No output was published.')))
                            self.progress.stop()
                        elif self.monitoring:
                            self.status.set(f"Watching hotfolder · {done} complete · {held} need attention")
                        pending = any(s.get('state') in {'Queued', 'Restoring export', 'Recovering finished master', 'Delivery queued', 'Update queued'} for s in result['statuses'].values())
                        self.production_next = monotonic() + (0.05 if pending or manual else 10.0)
                    self._sync_edit_controls()
                    if self.pending_close and not self.exporting and not self.pending_team_export:
                        self.pending_close = False
                        self.close()
                        if self.closed:
                            return
            except Empty:
                pass
            except (OSError, ValueError) as error:
                self.last_production_error = str(error)
                self.stop_monitor()
                self.status.set("Job could not be saved; automatic processing paused: " + str(error))
        if not self.production_busy and self.pending_team_export is not None:
            request, self.pending_team_export = self.pending_team_export, None
            self.active_team_export = request
            self.production_busy = True
            self.production_snapshot = deepcopy(request['snapshot'])
            control = self.production_control
            self.production_worker.submit(('team_export', request['id']),
                                          lambda engine, request=request, control=control: engine.export_selected(
                                              request['snapshot'], request['signature'], control=control, editor=request['editor']))
        elif self.monitoring and not self.production_busy and not self.exporting and monotonic() >= self.production_next:
            self.production_busy = True
            snapshot = self.session.snapshot()
            self.production_snapshot = deepcopy(snapshot)
            cancel = self.production_cancel
            control = self.production_control
            self.production_worker.submit(1, lambda engine: engine.tick(snapshot, cancel, control=control))
        self.root.after(100, self._production_poll)

    def _guard(self, callback):
        def guarded():
            if self.exporting or self.production_busy:
                self.status.set("Finishing the current team. Pause automatic processing before changing job settings.")
                return
            try:
                callback()
            except (ValueError, OSError, KeyError, StopIteration) as error:
                self.status.set(str(error))

        return guarded

    def _recent_labels(self):
        labels = []
        for value in self.recent_paths:
            path = Path(value)
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                labels.append(data.get("name") or "Saved job")
            except (OSError, ValueError, AttributeError):
                labels.append("Saved job (unavailable)")
        return labels

    def _load_recent(self):
        try:
            self.recent_paths = json.loads((self.data_dir / "recent.json").read_text())[
                -12:
            ]
        except (OSError, ValueError):
            self.recent_paths = []
        self.job_box["values"] = self._recent_labels()

    def _remember(self):
        if self.store.path:
            p = str(self.store.path)
            self.recent_paths = ([x for x in self.recent_paths if x != p] + [p])[-12:]
            (self.data_dir / "recent.json").write_text(json.dumps(self.recent_paths))
            self.job_box["values"] = self._recent_labels()
            self.job_box.current(len(self.recent_paths) - 1)

    def _discard(self):
        self._flush_live()
        return (
            not self.session
            or not self.session.dirty
            or messagebox.askyesno(
                "Unsaved review changes",
                "Discard unsaved changes and continue?",
                parent=self.root,
            )
        )

    def _open_recent(self, event=None):
        if self.exporting or self.production_busy:
            return
        index = self.job_box.current()
        if index >= 0 and self._discard():
            self._guard(
                lambda: self.set_job(self.store.load(Path(self.recent_paths[index])))
            )()

    def choose_team_folder(self):
        path = filedialog.askdirectory(title="Choose incoming hotfolder (team folders go inside)", parent=self.root)
        if not path:
            return
        self._flush_live()
        selected = Path(path).resolve()
        same = self.session and not self.session.job.get("is_demo") and selected == Path(self.session.job["incoming"]).resolve()
        if same:
            from .discovery import team_folders
            from .production import merge_inventory
            folders = team_folders(selected)
            for folder in folders:
                merge_inventory(self.session.job, folder)
            self.session.job["teams"] = [team for team in self.session.job["teams"] if team.get("preview_only") or not any(
                folder != Path(team["manifest"]["source_folder"]).resolve()
                and folder.is_relative_to(Path(team["manifest"]["source_folder"]).resolve())
                for folder in folders
            )]
            job = self.session.snapshot()
            if job["teams"]:
                job["selected_team"] = min(job["selected_team"], len(job["teams"]) - 1)
            self.set_job(job)
            self._autosave()
            return
        if self.session and self.session.dirty and not self._discard():
            return
        self.stop_monitor()
        self.store = JobStore()
        job = new_job(selected, allow_empty=True)
        if job["teams"]:
            job["selected_team"] = max(range(len(job["teams"])), key=lambda i: len(job["teams"][i]["manifest"]["athletes"]))
        self.set_job(job)
        self.session.dirty = True
        self._autosave()

    def choose_preview_team(self):
        if not self.session:
            self.choose_team_folder()
        if not self.session:
            return
        self.stop_monitor()
        self._flush_live()
        folder = filedialog.askdirectory(parent=self.root, title="Choose one preview team folder (athlete PNGs)")
        if not folder:
            return
        candidate = select_preview_folder(self.session.job, Path(folder))
        self.set_job(candidate)
        self._autosave()
        self.status.set("Preview only. Adjust the job defaults; automatic processing stays paused until you start it.")

    def new(self):
        if not self._discard():
            return
        path = filedialog.askdirectory(
            title="Choose incoming team folders", parent=self.root
        )
        if path:
            self.store = JobStore()
            self.set_job(new_job(Path(path), allow_empty=True))

    def demo(self):
        if self._discard():
            self.store = JobStore()
            self.set_job(make_demo(self.data_dir / "Demos" / uuid4().hex))

    def open(self):
        if not self._discard():
            return
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Open saved TeamBuilder job",
            filetypes=[("TeamBuilder job", "*.json")],
        )
        if path:
            self.set_job(self.store.load(Path(path)))

    def save(self, copy=False):
        self._flush_live()
        if not self.session:
            return
        path = None if copy else self.store.path
        if path is None:
            chosen = filedialog.asksaveasfilename(
                parent=self.root,
                title="Save TeamBuilder job",
                defaultextension=".json",
                initialfile=self.session.job["name"]
                + (" copy" if copy else "")
                + ".json",
            )
            if not chosen:
                return
            path = Path(chosen)
        self.store.save(self.session.job, path)
        self.session.dirty = False
        self._remember()
        self.status.set("Job and all manual corrections saved.")

    def import_team(self):
        self._flush_live()
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Import verified team manifest",
            filetypes=[("Team manifest", "*.json")],
        )
        if path:
            job = import_manifest(
                self.session.job if self.session else None, Path(path)
            )
            self.set_job(job)
            self.session.dirty = True

    def set_job(self, job):
        if self.production_busy:
            raise ValueError("Pause and finish the current team before changing jobs.")
        self.saved_fingerprint = None
        self.job_generation += 1
        self.inventory_last = float("-inf")
        self.inventory_force = True
        self.stop_monitor()
        self._flush_live()
        self.token += 1
        self.session = ReviewSession(job)
        self.production_control = ProductionControl()
        for team in self.session.job['teams']:
            if team.get('edit_hold'):
                self.production_control.hold(team['manifest']['source_folder'], team['edit_hold'])
        self.team_status = {}
        self.selected_id = None
        self._clear_view()
        self.teams.delete(*self.teams.get_children())
        for i, team in enumerate(job["teams"]):
            m = team["manifest"]
            self.teams.insert(
                "",
                "end",
                iid=str(i),
                text=m["team_name"],
                values=(
                    len(m["athletes"]),
                    "Preview only" if team.get("preview_only") else ("Exported" if team["exports"] else "Not checked"),
                ),
            )
        self._update_setup_summary()
        if job["teams"]:
            self.teams.selection_set(str(job["selected_team"]))
            self._load_team()
        else:
            self.title.set("Waiting for team folders")
            self.athletes.delete(*self.athletes.get_children())
            self.athlete_count.set("0")
            self.distribution.set("—")

    def select_team(self, event=None):
        if self.exporting or not self.session:
            return
        selection = self.teams.selection()
        if selection and int(selection[0]) != self.session.job["selected_team"]:
            self._flush_live()
            self.session.select_team(int(selection[0]))
            self.selected_id = None
            self._clear_view()
            self._load_team()

    def _load_team(self):
        if not self.session.job["teams"]:
            return
        self.title.set(self.session.manifest["team_name"])
        from .styles import effective_settings, large_style_applies
        values = asdict(CompositionSettings()) | effective_settings(self.session.job, self.session.team)
        self.settings_scope.set('3+ row layout defaults' if large_style_applies(self.session.job, self.session.team) else 'Job defaults (1–2 rows)')
        self.loading_form = True
        try:
            for key, var in self.values.items():
                var.set(f"{values[key] * (100 if key in ('group_scale', 'overlap_fraction') else 1):g}")
            self._refresh_readouts()
            self._sync_rows()
        finally:
            self.loading_form = False
        available = {e["id"] for e in self.session.manifest["athletes"]}
        if self.selected_id not in available:
            self.selected_id = self.session.manifest["athletes"][0]["id"]
        self.athletes.delete(*self.athletes.get_children())
        for entry in self.session.manifest["athletes"]:
            self.athletes.insert("", "end", iid=entry["id"],
                                 values=(entry["file"], "—", "Waiting for analysis"))
        self.request_view()
        self._sync_edit_controls()

    def choose_templates(self):
        self._flush_live()
        if not self.session:
            return
        path = filedialog.askdirectory(
            parent=self.root, title="Choose job template folder"
        )
        if path:
            self.session.job["templates"] = path
            self.session.job.pop("background", None)
            self.session.job.pop("foreground", None)
            for team in self.session.job["teams"]:
                team["templates"] = ""
            preset = self.session.job["template_presets"].get(path)
            if preset:
                self.session.manifest["settings"] = deepcopy(preset)
            self.session.touch()
            self._load_team()

    def choose_output(self):
        if self.session:
            path = filedialog.askdirectory(
                parent=self.root, title="Choose completed-image destination"
            )
            if path:
                from .review import validate_job

                candidate = self.session.snapshot()
                candidate["output"] = path
                validate_job(candidate, Path.cwd())
                self.session.job["output"] = path
                self.session.touch()
                self.status.set(
                    "Completed-image destination updated; save the job to retain it."
                )

    def choose_rows(self):
        if self.session:
            path = filedialog.askopenfilename(
                parent=self.root,
                title="Choose row-count CSV",
                filetypes=[("CSV", "*.csv")],
            )
            if path:
                from .rows import RowTable

                RowTable.load(Path(path))
                self.session.job["row_csv"] = path
                self.session.touch()
                self.request_view()

    def apply_settings(self):
        if self.session:
            values = {
                k: float(v.get()) / (100 if k in ("group_scale", "overlap_fraction") else 1)
                for k, v in self.values.items()
            }
            self.session.settings(values)
            self._autosave()
            self._refresh_readouts()
            self.request_view()

    def apply_rows(self):
        if self.session:
            self._adopt_ranks()
            self.session.manual_rows(
                tuple(int(v.strip()) for v in self.row_counts.get().split(","))
            )
            self.request_view()

    def auto_rows(self):
        if self.session:
            self.session.request_rows(None)
            self._sync_rows()
            self.request_view()

    def confirm_scale(self):
        if self.session:
            self.session.confirm_scale()
            self.request_view()

    def _adopt_ranks(self):
        if not self.session or not self.view:
            return
        versions = self.session.team.setdefault("review_hashes", {})
        for record in self.view.analysis.report["athletes"]:
            capture = record.get("capture", {})
            if capture.get("relative_height") is not None:
                entry = self.session.entry(record["id"])
                if entry["capture"].get("relative_height") is None:
                    entry["capture"].update(capture)
                if record.get("sha256"):
                    versions[record["id"]] = record["sha256"]

    def _correct_head(self, identity, box):
        self._adopt_ranks()
        self.session.correct_head(identity, box)

    def confirm_head(self):
        if self.session and self.selected_id:
            record = self._record()
            box = self.session.entry(self.selected_id).get("manual_head") or (
                list(record["head"].values()) if record.get("head") else None
            )
            if box is None:
                raise ValueError("Draw a head box on the athlete preview first.")
            self._correct_head(self.selected_id, box)
            self.request_view()

    def _rows(self):
        if not self.view or not self.view.analysis.layout:
            raise ValueError(
                "Build a valid layout before rearranging rows. Exclude or replace the unreadable source first."
            )
        return rows_from_layout(self.view.analysis.layout)

    def move_slot(self, direction):
        if not self.session or not self.selected_id:
            return
        self.session.move(self.selected_id, self._rows(), direction=direction)
        self.request_view()

    def move_row(self):
        if not self.session or not self.selected_id:
            return
        self.session.move(
            self.selected_id, self._rows(), target_row=int(self.target_row.get()) - 1
        )
        self.request_view()

    def rank(self, taller):
        self._adopt_ranks()
        if not self.session or not self.selected_id:
            return
        self.session.rank(self.selected_id, taller)
        self.request_view()

    def exclude(self):
        if not self.session or not self.selected_id or self.exporting:
            return
        try:
            entry = self.session.entry(self.selected_id)
            edit = (self.session.manifest["source_folder"], self.selected_id, not entry.get("excluded", False))
            if self.monitoring or self.production_busy:
                self._begin_team_edit()
            self._apply_exclusion(*edit)
        except (KeyError, ValueError, StopIteration) as error:
            self.status.set("Could not update this athlete: " + str(error))

    def _apply_exclusion(self, source, identity, desired):
        index = next((i for i, t in enumerate(self.session.job["teams"]) if t["manifest"]["source_folder"] == source), None)
        if index is None:
            return
        self.session.job["selected_team"] = index
        entry = next((e for e in self.session.manifest["athletes"] if e["id"] == identity), None)
        if entry is None:
            self.refresh_preview()
            return
        if bool(entry.get("excluded", False)) != desired:
            if self.session.team.get("production", {}).get("state") == "Completed":
                self.session.team["edited_completed"] = True
            self.session.exclude(identity)
        self.selected_id = identity
        self._autosave()
        self._update_queue()
        self.request_view()

    def select_athlete(self, event=None):
        selected = self.athletes.selection()
        if not self.exporting and selected and selected[0] != self.selected_id:
            self.selected_id = selected[0]
            self.show_review()
            self.tabs.select(1)
            self.request_view()

    def request_view(self, refresh=False):
        if not self.session or not self.session.job["teams"] or self.exporting:
            return
        if self._team_editing():
            self._autosave()
        self.view_pending = True
        self.token += 1
        token = self.token
        job, selected = self.session.snapshot(), self.selected_id
        self.export_button.state(["disabled"])
        self.progress.start(12)
        self.status.set(
            "Analyzing sources…"
            if refresh or self.view is None
            else "Updating preview…"
        )
        self.worker.submit(
            (token, "view"), lambda engine: engine.view(job, selected, refresh)
        )

    def _clear_view(self):
        if self.view:
            self.view.close()
        self.view = None
        self.view_pending = False
        self.export_button.state(["disabled"])
        self._draw_panorama()
        self._draw_portrait()

    def _record(self):
        if self.view:
            return next(
                (
                    r
                    for r in self.view.analysis.report["athletes"]
                    if r["id"] == self.selected_id
                ),
                {},
            )
        return {}

    def _drain(self):
        if self.closed:
            return
        try:
            while True:
                token, value, error = self.worker.results.get_nowait()
                if token == -1:
                    self.status.set(error)
                    self.progress.stop()
                    continue
                if token[0] != self.token:
                    if hasattr(value, "close"):
                        value.close()
                    continue
                self.view_pending = False
                self.progress.stop()
                if error:
                    self.status.set(error)
                    self._clear_view()
                else:
                    if self.view:
                        self.view.close()
                    self.view = value
                    if value.composition_reference and self.session.job.get('composition_reference') != value.composition_reference:
                        self.session.job['composition_reference'] = deepcopy(value.composition_reference)
                        self.session.touch()
                        self._autosave()
                        self.request_view()
                        continue
                    self._update_setup_summary()
                    if value.analysis.layout and not self.session.job.get("job_settings", {}).get("foreground_framing") and self.session.job.get("base_scale") is None and not self.session.job.get("is_demo") and not self.production_busy and not self.monitoring:
                        factor = self.session.job.get("job_settings", {}).get("group_scale", 1.0)
                        self.session.job["base_scale"] = value.analysis.layout.global_scale / factor * 0.85
                        self.session.job["capture_canvas"] = value.analysis.report.get("capture_canvas")
                        self.session.touch()
                        self._autosave()
                        self.request_view()
                        continue
                    self._fill_lists()
                    self._draw_panorama()
                    self._draw_portrait()
                    self._sync_edit_controls()
                    issues = value.analysis.report["issues"]
                    if issues or not value.templates_ready:
                        self.status.set("Needs attention — see the team message above.")
                    elif self.session.team.get("production", {}).get("state") == "Completed":
                        if self.session.team['production'].get('preview_pending'):
                            self.status.set('Settings pending · Start / apply settings will update completed images and destinations')
                        else:
                            self.status.set("Completed automatically · team preview ready")
                    else:
                        self.status.set("Team preview ready · start automatic processing to render and deliver")
                    if self._team_editing():
                        self.status.set('Editing selected team only · other teams continue · Export replaces the existing JPEG')
                    if self.export_after_view:
                        source = self.export_after_view
                        self.export_after_view = False
                        if source == self.session.manifest['source_folder']:
                            self.export()

        except Empty:
            pass
        if not self.closed:
            self.root.after(80, self._drain)

    def _fill_lists(self):
        report = (
            self.view.analysis.report if self.view else {"athletes": [], "issues": []}
        )
        row_map = (
            {p.athlete_id: p.row + 1 for p in self.view.analysis.layout.placements}
            if self.view and self.view.analysis.layout
            else {}
        )
        self.athletes.delete(*self.athletes.get_children())
        for r in report["athletes"]:
            label = (
                "Excluded"
                if r["status"] == "excluded"
                else (r["issues"][0] if r["issues"] else ("Transparency ready" if r.get("detection_method", '').startswith('alpha-top-') else "Automatic detection OK"))
            )
            self.athletes.insert(
                "",
                "end",
                iid=r["id"],
                values=(r["file"], row_map.get(r["id"], "—"), label),
            )
        if self.selected_id and self.athletes.exists(self.selected_id):
            self.athletes.selection_set(self.selected_id)
        active = sum(
            not e.get("excluded", False) for e in self.session.manifest["athletes"]
        )
        self.title.set(f"{self.session.manifest['team_name']}  ·  {active} athletes")
        self.teams.item(
            str(self.session.job["selected_team"]),
            values=(
                active,
                "Preview only" if self.session.team.get("preview_only") else self.session.team.get("production", {}).get("state") or (
                    "Needs attention" if report["issues"] or (self.view and not self.view.templates_ready)
                    else ("Exported" if self.session.team["exports"] else "Ready")),
            ),
        )
        exported = sum(bool(t["exports"]) or t.get("production", {}).get("state") == "Completed" for t in self.session.job["teams"])
        previews = sum(bool(t.get("preview_only")) for t in self.session.job["teams"])
        held = sum(t.get("production", {}).get("state") in {"Needs attention", "Retry needed", "Retry pending"} for t in self.session.job["teams"])
        self.summary.set(f"{len(self.session.job['teams']) - previews} teams · {exported} complete · {held} need attention" + (f" · {previews} preview" if previews else ""))
        layout = self.view.analysis.layout if self.view else None
        if layout:
            self.row_counts.set(", ".join(map(str, layout.row_counts)))
        else:
            from .rows import RowTable

            if active:
                self.row_counts.set(
                    ", ".join(
                        map(
                            str,
                            RowTable.load(
                                Path(self.session.job["row_csv"])
                                if self.session.job["row_csv"]
                                else Path(__file__).parent / "data/row_counts.csv"
                            ).for_count(active),
                        )
                    )
                )
        problems = [i for r in report["athletes"] for i in r["issues"]] + report[
            "issues"
        ]
        if self.view and not self.view.templates_ready:
            problems.insert(
                0, self.view.template_issue + " Open Job setup to fix templates."
            )
        production = self.session.team.get("production", {})
        if production.get("message"):
            problems.insert(0, production["message"])
        if self.view and self.view.draft:
            problems.insert(0, "Showing all source images while detection issues are resolved. Use Sources & issues for the specific error.")
        self.details.set(
            "\n".join(problems[:2])
            + (
                f"\n{len(problems) - 2} more review items; select athletes for details."
                if len(problems) > 2
                else ""
            )
        )
        if not problems and production.get("notice"):
            self.details.set(production["notice"])
        elif not problems and layout and layout.fit_limits:
            limiting = min(layout.fit_limits, key=layout.fit_limits.get)
            reason = {"front_framing": "waist-up framing or the job size setting", "width": "available width",
                      "head_top": "top of the placement box", "head_envelope": "vertical space"}[limiting]
            self.details.set("Automatic fit: athlete size is limited by " + reason + ".")
            if layout.fit_notes:
                self.details.set(self.details.get() + "\n" + " ".join(layout.fit_notes))
        signature = production.get('render_signature')
        pending = bool(not problems and signature and self.view and
                       (production.get('render_request') != self.view.render_request if production.get('render_request')
                        else signature != self.view.review_signature))
        if pending:
            self.details.set('Preview has newer settings. Start / apply settings updates the JPEG and configured destinations. Each changed version is sent once.')
        if production.get('preview_pending', False) != pending:
            production['preview_pending'] = pending
            self._update_queue()
        self.issue_label.configure(foreground="#92400E" if problems else ROYAL)
        self._sync_rows(layout.row_counts if layout else None)
        record = self._record()
        anchors = self.session.team["anchors"].get(self.selected_id, {})
        height = (
            self.session.entry(self.selected_id)["capture"].get("relative_height")
            if self.selected_id
            else None
        )
        height = height or record.get("capture", {}).get("relative_height")
        state = [
            "Head: "
            + (
                "confirmed"
                if self.selected_id
                and self.session.entry(self.selected_id).get("manual_head")
                else ("detected automatically" if record.get("head") else "needs attention")
            ),
            "Manual height top: " + ("set" if "height_top" in anchors else "not set (optional)"),
            "Manual feet: " + ("set" if "floor_y" in anchors else "not set (optional)"),
            "Height order: " + ("available" if height else "needs measurement"),
        ]
        fast = bool(self.session.job.get("job_settings", {}).get("transparency_mode"))
        if fast and not self.session.job.get('job_settings', {}).get('hybrid_placement'):
            self.head_modes.pack_forget()
            self.confirm_head_button.pack_forget()
            self.head_help.configure(text="Fast placement uses transparency. No head approval is needed. Exclude or replace an incorrect source below.")
            state = ["Placement: transparency", "Height order: " + ("available" if height else "waiting for a valid PNG")]
            if self.selected_id and self.session.entry(self.selected_id).get("excluded", False):
                state = ["Excluded from the team. Restore this image to include it again."]
        else:
            self.head_modes.pack(fill="x", pady=6, before=self.head_help)
            self.head_help.configure(text="Placement is automatic; approval is not required. Drag a head box only to correct an error. Height/feet markers are optional.")
            if fast:
                self.confirm_head_button.pack_forget()
                state[0] = 'Placement: ' + ('face-centered' if record.get('face') else 'silhouette fallback')
            else:
                self.confirm_head_button.pack(fill="x", after=self.head_help)
        self.athlete_status.set("\n".join(state + record.get("issues", []) + record.get('warnings', [])))

    @staticmethod
    def _fit(image, canvas):
        w, h = max(1, canvas.winfo_width() - 20), max(1, canvas.winfo_height() - 20)
        ratio = min(w / image.width, h / image.height)
        size = max(1, round(image.width * ratio)), max(1, round(image.height * ratio))
        return (
            ratio,
            size,
            (canvas.winfo_width() - size[0]) / 2,
            (canvas.winfo_height() - size[1]) / 2,
        )

    def _draw_panorama(self):
        self.canvas.delete("all")
        self.panorama_map = None
        if not self.view or self.view.panorama is None:
            self.canvas.create_text(
                max(10, self.canvas.winfo_width() / 2),
                max(10, self.canvas.winfo_height() / 2),
                text=("Team preview\nAnalyze the selected team, then resolve source review items."
                      if self.session else "Choose team folder…\nSelect athlete PNGs or a folder containing teams."),
                fill="white",
                justify="center",
                width=500,
            )
            return
        image = self.view.panorama
        ratio, size, x, y = self._fit(image, self.canvas)
        with image.resize(size, Image.Resampling.LANCZOS) as resized:
            self.photos["panorama"] = ImageTk.PhotoImage(resized, master=self.root)
        self.canvas.create_image(x, y, anchor="nw", image=self.photos["panorama"])
        if self.view.analysis.layout is None:
            return
        scale = ratio * 0.2
        self.panorama_map = (x, y, scale)
        area = CompositionSettings(**self.session.manifest.get("settings", {})).area
        self.canvas.create_rectangle(
            x + area.left * scale,
            y + area.top * scale,
            x + area.right * scale,
            y + area.bottom * scale,
            outline=SKY,
            dash=(5, 4),
        )
        if self.center_guides.get():
            cx, cy = x + area.center_x * scale, y + (area.top + area.bottom) / 2 * scale
            self.canvas.create_line(cx, y, cx, y + 2400 * scale, fill=SKY, dash=(8, 4), tags="center-guide")
            self.canvas.create_line(x, cy, x + 7200 * scale, cy, fill=SKY, dash=(8, 4), tags="center-guide")
            framing = self.view.analysis.layout.framing
            if framing:
                fy = y + framing["cover_line_in"] * PPI * scale
                self.canvas.create_line(x + area.left * scale, fy, x + area.right * scale, fy,
                                        fill=ORANGE, dash=(5, 4), tags="foreground-guide")
        for p in self.view.analysis.layout.placements:
            if p.athlete_id == self.selected_id and str(self.tabs) in self.main.panes():
                b = p.head
                self.canvas.create_rectangle(
                    x + b.left * scale,
                    y + b.top * scale,
                    x + b.right * scale,
                    y + b.bottom * scale,
                    outline=ORANGE,
                    width=2,
                )

    def _draw_portrait(self):
        self.portrait.delete("all")
        self.portrait_map = None
        if not self.view or self.view.portrait is None:
            return
        ratio, size, x, y = self._fit(self.view.portrait, self.portrait)
        with self.view.portrait.resize(size, Image.Resampling.LANCZOS) as resized:
            self.photos["portrait"] = ImageTk.PhotoImage(resized, master=self.root)
        self.portrait.create_image(x, y, anchor="nw", image=self.photos["portrait"])
        sx, sy = (
            size[0] / self.view.portrait_size[0],
            size[1] / self.view.portrait_size[1],
        )
        self.portrait_map = (x, y, sx, sy)
        entry = self.session.entry(self.selected_id)
        record = self._record()
        box = entry.get("manual_head") or (
            list(record["head"].values()) if record.get("head") else None
        )
        if box:
            l, t, r, b = box
            self.portrait.create_rectangle(
                x + l * sx, y + t * sy, x + r * sx, y + b * sy, outline=ORANGE, width=2
            )
        for kind, anchor in (
            self.session.team["anchors"].get(self.selected_id, {}).items()
        ):
            py = y + anchor * sy
            self.portrait.create_line(
                x,
                py,
                x + size[0],
                py,
                fill=ROYAL if kind == "floor_y" else "#047857",
                width=2,
            )

    def _source_point(self, event):
        if not self.portrait_map or not self.view:
            return None
        x, y, sx, sy = self.portrait_map
        px, py = (event.x - x) / sx, (event.y - y) / sy
        if (
            0 <= px <= self.view.portrait_size[0]
            and 0 <= py <= self.view.portrait_size[1]
        ):
            return px, py
        return None

    def _portrait_press(self, event):
        if not self.session or (self.session.job.get("job_settings", {}).get("transparency_mode") and not self.session.job.get("job_settings", {}).get("hybrid_placement")):
            return
        if self.exporting:
            return
        point = self._source_point(event)
        if point:
            if self.mode.get() == "Head box":
                self.drag_start = point
            else:
                kind = "floor_y" if self.mode.get() == "Feet" else "height_top"
                self._team_guard(
                    lambda: self.session.anchor(self.selected_id, kind, point[1])
                )()
                self.request_view()

    def _portrait_motion(self, event):
        if not self.session or (self.session.job.get("job_settings", {}).get("transparency_mode") and not self.session.job.get("job_settings", {}).get("hybrid_placement")):
            return
        if self.drag_start and self.portrait_map and self.mode.get() == "Head box":
            self.portrait.delete("drag")
            x, y, sx, sy = self.portrait_map
            self.portrait.create_rectangle(
                x + self.drag_start[0] * sx,
                y + self.drag_start[1] * sy,
                event.x,
                event.y,
                outline=ORANGE,
                width=2,
                tags="drag",
            )

    def _portrait_release(self, event):
        if not self.session or (self.session.job.get("job_settings", {}).get("transparency_mode") and not self.session.job.get("job_settings", {}).get("hybrid_placement")):
            return
        end = self._source_point(event)
        if (
            self.drag_start
            and end
            and self.mode.get() == "Head box"
            and not self.exporting
        ):
            a, b = self.drag_start, end
            box = [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]
            self._team_guard(lambda: self._correct_head(self.selected_id, box))()
            self.request_view()
        self.drag_start = None

    def _group_press(self, event):
        self.drag_start = None
        if self.exporting or not self.panorama_map:
            return
        x, y, scale = self.panorama_map
        px, py = (event.x - x) / scale, (event.y - y) / scale
        for p in reversed(self.view.analysis.layout.placements):
            if p.head.left <= px <= p.head.right and p.head.top <= py <= p.head.bottom:
                if self.monitoring or self.production_busy:
                    self._begin_team_edit()
                self.selected_id = p.athlete_id
                self.athletes.selection_set(p.athlete_id)
                self.drag_start = (event.x, event.y)
                self._draw_panorama()
                break

    def _group_release(self, event):
        if self.drag_start and self.panorama_map and self._team_editable():
            scale = self.panorama_map[2]
            previous = (
                self.session.manifest.get("corrections", {})
                .get("offsets_in", {})
                .get(self.selected_id, [0, 0])
            )
            dx, dy = (
                (event.x - self.drag_start[0]) / (scale * PPI),
                (event.y - self.drag_start[1]) / (scale * PPI),
            )
            self.session.offset(
                self.selected_id,
                round((previous[0] + dx) * 8) / 8,
                round((previous[1] + dy) * 8) / 8,
            )
            self.request_view()
        self.drag_start = None

    def export(self):
        if self._flush_live():
            self.export_after_view = self.session.manifest['source_folder']
            return
        if (
            self.exporting
            or self.view_pending
            or not self.view
            or not self.view.analysis.layout
            or not self.view.templates_ready
        ):
            return
        if self.view.analysis.report["issues"] and not messagebox.askyesno(
            "Review layout warnings",
            "This layout has visibility or placement warnings. Export the reviewed image anyway?",
            parent=self.root,
        ):
            return
        if not self.session:
            return
        self._begin_team_edit()
        self._ensure_production_worker()
        snapshot = self.session.snapshot()
        signature = self.view.review_signature
        self.token += 1
        self.exporting = True
        self.pending_team_export = {'id': uuid4().hex, 'snapshot': snapshot, 'signature': signature,
                                    'source': self.session.manifest['source_folder'],
                                    'editor': self.session.team['edit_hold']}
        self._sync_edit_controls()
        self.progress.start(12)
        self.status.set('Queued corrected team export. Its existing JPEG will be replaced after the current team finishes.')

    def close(self):
        if self.exporting or self.production_busy:
            self.stop_monitor()
            self.pending_close = True
            self.status.set("Finishing the current export before closing…")
            return
        self._flush_live()
        if self.session and self.session.dirty:
            answer = messagebox.askyesnocancel(
                "Save review changes", "Save this job before closing?", parent=self.root
            )
            if answer is None:
                return
            if answer:
                self._guard(self.save)()
                if self.session.dirty:
                    return
        self.stop_monitor()
        self.closed = True
        if self.production_worker:
            self.production_worker.close()
        self.inventory_worker.close()
        self.worker.close()
        if self.view:
            self.view.close()
        # Destroy UI objects only on the main thread and remove pending callbacks.
        for callback in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", callback)
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--job", type=Path)
    mode.add_argument("--demo", action="store_true")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = tk.Tk()
    demo = make_demo(support_dir() / "Demos" / uuid4().hex) if args.demo else None
    app = TeamBuilderApp(root, job=demo)
    if args.smoke_test:
        from .detection import VisionDetector
        from .rows import RowTable

        RowTable.load(Path(__file__).parent / "data/row_counts.csv")
        if getattr(sys, "frozen", False) and not VisionDetector().helper.is_file():
            raise RuntimeError("Packaged native detector is missing.")
        root.withdraw()
        root.after(500, app.close)
    if args.job:
        try:
            app.set_job(app.store.load(args.job))
            app._remember()
        except (OSError, ValueError, KeyError) as error:
            app.status.set(str(error))
    root.mainloop()


if __name__ == "__main__":
    main()
