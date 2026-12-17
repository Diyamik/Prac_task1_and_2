from __future__ import annotations

import math
from pathlib import Path
import random
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from astar_model import AStarModel
from traffic_model import TrafficConfig, TrafficSimulation


BG = "#071016"
BG_DEEP = "#040a0f"
SURFACE = "#0c1820"
SURFACE_2 = "#101f29"
SURFACE_3 = "#152832"
TEXT = "#edf7f4"
MUTED = "#91a8ad"
FAINT = "#627a80"
LINE = "#27404a"
CYAN = "#3fe0d0"
GREEN = "#64e572"
RED = "#ff6577"
AMBER = "#ffbe55"
BLUE = "#5da9ff"
PURPLE = "#b48cff"


class LabeledScale(tk.Frame):
    def __init__(self, parent, text, variable, start, end, formatter, command=None, resolution=None):
        super().__init__(parent, bg=SURFACE)
        self.variable = variable
        self.formatter = formatter
        self.command = command
        self.resolution = resolution
        header = tk.Frame(self, bg=SURFACE)
        header.pack(fill="x")
        tk.Label(header, text=text, bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.output = tk.Label(header, bg=SURFACE, fg=TEXT, font=("Consolas", 9, "bold"))
        self.output.pack(side="right")
        self.scale = ttk.Scale(self, from_=start, to=end, variable=variable, command=self._changed)
        self.scale.pack(fill="x", pady=(4, 0))
        self._changed(variable.get())

    def _changed(self, value):
        number = float(value)
        if self.resolution:
            number = round(number / self.resolution) * self.resolution
            self.variable.set(number)
        self.output.configure(text=self.formatter(number))
        if self.command:
            self.command()


class TrafficTab(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.model = TrafficSimulation()
        self.running = False
        self.accumulator = 0.0
        self.last_tick = time.perf_counter()
        self.last_history_sample = -1.0
        self.history: list[dict] = []
        self._build_variables()
        self._build_ui()
        self.bind_all("<KeyPress>", self._keyboard, add="+")
        self.after(16, self._tick)

    def _build_variables(self):
        cfg = self.model.config
        self.mean_interval = tk.DoubleVar(value=cfg.mean_interval)
        self.distribution = tk.StringVar(value=cfg.speed_distribution)
        self.speed_min = tk.DoubleVar(value=cfg.speed_min_kmh)
        self.speed_max = tk.DoubleVar(value=cfg.speed_max_kmh)
        self.speed_mean = tk.DoubleVar(value=cfg.speed_mean_kmh)
        self.speed_std = tk.DoubleVar(value=cfg.speed_std_kmh)
        self.min_gap = tk.DoubleVar(value=cfg.min_gap)
        self.max_gap = tk.DoubleVar(value=cfg.max_gap)
        self.acceleration = tk.DoubleVar(value=cfg.acceleration)
        self.braking = tk.DoubleVar(value=cfg.braking)
        self.forced_duration = tk.DoubleVar(value=cfg.forced_brake_duration)
        self.count_text = tk.StringVar(value="0")
        self.speed_text = tk.StringVar(value="0 км/ч")
        self.queue_text = tk.StringVar(value="0")
        self.completed_text = tk.StringVar(value="0")
        self.jam_text = tk.StringVar(value="0,0 с")
        self.state_text = tk.StringVar(value="Готово")
        self.clock_text = tk.StringVar(value="00:00")
        self.inspector_text = tk.StringVar(value="Нажмите на машину, чтобы увидеть её скорость")

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0, minsize=310)
        self.grid_rowconfigure(0, weight=1)

        main = tk.Frame(self, bg=BG)
        main.grid(row=0, column=0, sticky="nsew", padx=(14, 7), pady=14)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        heading = tk.Frame(main, bg=BG)
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        tk.Label(heading, text="ВОЛНА ТОРМОЖЕНИЯ", bg=BG, fg=CYAN, font=("Segoe UI", 9, "bold")).pack(side="left")
        tk.Label(heading, textvariable=self.clock_text, bg=BG, fg=TEXT, font=("Consolas", 11, "bold")).pack(side="right")

        canvas_frame = tk.Frame(main, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        canvas_frame.grid(row=1, column=0, sticky="nsew")
        canvas_frame.grid_columnconfigure(0, weight=1)
        canvas_frame.grid_rowconfigure(1, weight=1)
        toolbar = tk.Frame(canvas_frame, bg=SURFACE_2, height=38)
        toolbar.grid(row=0, column=0, sticky="ew")
        tk.Label(toolbar, textvariable=self.state_text, bg=SURFACE_2, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(side="left", padx=12, pady=9)
        tk.Label(toolbar, text="Клик по машине — скорость · Пробел — тормозить", bg=SURFACE_2, fg=FAINT, font=("Segoe UI", 8)).pack(side="right", padx=12)
        self.canvas = tk.Canvas(canvas_frame, bg="#071219", height=270, highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<Button-1>", self._canvas_click)

        stats = tk.Frame(main, bg=BG)
        stats.grid(row=2, column=0, sticky="ew", pady=(9, 0))
        for column in range(5):
            stats.grid_columnconfigure(column, weight=1)
        self._stat(stats, 0, "НА ДОРОГЕ", self.count_text, "машин")
        self._stat(stats, 1, "СРЕДНЯЯ СКОРОСТЬ", self.speed_text, "")
        self._stat(stats, 2, "В ПРОБКЕ", self.queue_text, "машин", AMBER)
        self._stat(stats, 3, "ПОКИНУЛИ УЧАСТОК", self.completed_text, "машин")
        self.jam_card = self._stat(stats, 4, "УСТОЙЧИВАЯ ПРОБКА", self.jam_text, "20 секунд", RED)

        self.inspector = tk.Label(
            main,
            textvariable=self.inspector_text,
            bg=SURFACE_2,
            fg=MUTED,
            anchor="w",
            padx=12,
            pady=8,
            font=("Segoe UI", 9),
            highlightbackground=LINE,
            highlightthickness=1,
        )
        self.inspector.grid(row=3, column=0, sticky="ew", pady=(9, 0))

        history_frame = tk.Frame(main, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        history_frame.grid(row=4, column=0, sticky="ew", pady=(9, 0))
        history_header = tk.Frame(history_frame, bg=SURFACE)
        history_header.pack(fill="x", padx=12, pady=(8, 2))
        tk.Label(history_header, text="СКОРОСТЬ И РАЗМЕР ОЧЕРЕДИ · 120 С", bg=SURFACE, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(history_header, text="— скорость", bg=SURFACE, fg=BLUE, font=("Segoe UI", 8)).pack(side="right", padx=(8, 0))
        tk.Label(history_header, text="— очередь", bg=SURFACE, fg=AMBER, font=("Segoe UI", 8)).pack(side="right")
        self.chart = tk.Canvas(history_frame, bg=SURFACE, height=180, highlightthickness=0)
        self.chart.pack(fill="x", padx=6, pady=(0, 6))

        sidebar = tk.Frame(self, bg=SURFACE, width=310, highlightbackground=LINE, highlightthickness=1)
        sidebar.grid(row=0, column=1, sticky="nsew", padx=(7, 14), pady=14)
        sidebar.grid_propagate(False)

        tk.Label(sidebar, text="УПРАВЛЕНИЕ", bg=SURFACE, fg=TEXT, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=14, pady=(14, 8))
        buttons = tk.Frame(sidebar, bg=SURFACE)
        buttons.pack(fill="x", padx=12)
        self.toggle_button = ttk.Button(buttons, text="Запустить", command=self.toggle)
        self.toggle_button.pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(buttons, text="Сбросить", command=self.reset).pack(side="left", fill="x", expand=True, padx=(4, 0))
        ttk.Button(sidebar, text="Резко затормозить машину", command=self.trigger_brake, style="Danger.TButton").pack(fill="x", padx=12, pady=(8, 0))
        ttk.Button(sidebar, text="Сценарий «устойчивая пробка»", command=self.preset).pack(fill="x", padx=12, pady=(8, 12))

        generation = tk.LabelFrame(sidebar, text="  ГЕНЕРАЦИЯ  ", bg=SURFACE, fg=MUTED, bd=1, relief="solid", font=("Segoe UI", 9, "bold"))
        generation.pack(fill="x", padx=12, pady=(0, 10))
        LabeledScale(generation, "Средний интервал", self.mean_interval, 0.35, 3.0, lambda v: f"{v:.2f} с").pack(fill="x", padx=10, pady=(8, 5))
        row = tk.Frame(generation, bg=SURFACE)
        row.pack(fill="x", padx=10, pady=5)
        tk.Label(row, text="Распределение", bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        ttk.Combobox(row, textvariable=self.distribution, values=("normal", "uniform"), state="readonly", width=12).pack(side="right")
        LabeledScale(generation, "Средняя скорость", self.speed_mean, 35, 110, lambda v: f"{v:.0f} км/ч", resolution=1).pack(fill="x", padx=10, pady=5)
        LabeledScale(generation, "Отклонение", self.speed_std, 1, 25, lambda v: f"{v:.0f} км/ч", resolution=1).pack(fill="x", padx=10, pady=5)
        LabeledScale(generation, "Минимум", self.speed_min, 25, 100, lambda v: f"{v:.0f} км/ч", resolution=1).pack(fill="x", padx=10, pady=5)
        LabeledScale(generation, "Максимум", self.speed_max, 35, 130, lambda v: f"{v:.0f} км/ч", resolution=1).pack(fill="x", padx=10, pady=(5, 9))

        behavior = tk.LabelFrame(sidebar, text="  ПОВЕДЕНИЕ  ", bg=SURFACE, fg=MUTED, bd=1, relief="solid", font=("Segoe UI", 9, "bold"))
        behavior.pack(fill="x", padx=12)
        LabeledScale(behavior, "Начало торможения", self.min_gap, 8, 60, lambda v: f"{v:.0f} м", resolution=1).pack(fill="x", padx=10, pady=(8, 5))
        LabeledScale(behavior, "Начало разгона", self.max_gap, 20, 120, lambda v: f"{v:.0f} м", resolution=1).pack(fill="x", padx=10, pady=5)
        LabeledScale(behavior, "Ускорение", self.acceleration, 0.2, 3, lambda v: f"{v:.1f} м/с²", resolution=0.1).pack(fill="x", padx=10, pady=5)
        LabeledScale(behavior, "Торможение", self.braking, 0.5, 8, lambda v: f"{v:.1f} м/с²", resolution=0.1).pack(fill="x", padx=10, pady=5)
        LabeledScale(behavior, "Резкое торможение", self.forced_duration, 1, 9, lambda v: f"{v:.1f} с", resolution=0.5).pack(fill="x", padx=10, pady=(5, 9))

    def _stat(self, parent, column, title, variable, suffix, accent=None):
        frame = tk.Frame(parent, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        frame.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 4, 0), ipadx=6, ipady=6)
        tk.Label(frame, text=title, bg=SURFACE, fg=FAINT, font=("Segoe UI", 7, "bold")).pack(anchor="w", padx=8, pady=(5, 0))
        tk.Label(frame, textvariable=variable, bg=SURFACE, fg=accent or TEXT, font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=8)
        tk.Label(frame, text=suffix, bg=SURFACE, fg=MUTED, font=("Segoe UI", 8)).pack(anchor="w", padx=8, pady=(0, 4))
        return frame

    def _config(self):
        return TrafficConfig(
            mean_interval=self.mean_interval.get(),
            speed_distribution=self.distribution.get(),
            speed_min_kmh=self.speed_min.get(),
            speed_max_kmh=self.speed_max.get(),
            speed_mean_kmh=self.speed_mean.get(),
            speed_std_kmh=self.speed_std.get(),
            min_gap=self.min_gap.get(),
            max_gap=max(self.max_gap.get(), self.min_gap.get() + 0.5),
            acceleration=self.acceleration.get(),
            braking=self.braking.get(),
            forced_brake_duration=self.forced_duration.get(),
        )

    def toggle(self):
        self.running = not self.running
        self.toggle_button.configure(text="Пауза" if self.running else "Запустить")

    def reset(self):
        self.running = False
        self.toggle_button.configure(text="Запустить")
        self.model.reset(self._config())
        self.history.clear()
        self.last_history_sample = -1.0
        self._update_view()

    def preset(self):
        self.mean_interval.set(0.55)
        self.distribution.set("normal")
        self.speed_mean.set(68)
        self.speed_std.set(8)
        self.min_gap.set(28)
        self.max_gap.set(58)
        self.acceleration.set(0.7)
        self.braking.set(4.1)
        self.forced_duration.set(5.5)
        self.model.reset(self._config())
        self.history.clear()
        self.last_history_sample = -1.0
        self.running = True
        self.toggle_button.configure(text="Пауза")

    def trigger_brake(self):
        if self.model.trigger_brake() is None:
            self.state_text.set("На дороге пока нет машин")

    def _keyboard(self, event):
        if not self.winfo_ismapped() or isinstance(event.widget, (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text)):
            return
        if event.keysym in {"space", "b", "B"}:
            self.trigger_brake()

    def _canvas_click(self, event):
        width = max(1, self.canvas.winfo_width())
        left = 28
        track = max(1, width - 56)
        position = (event.x - left) / track * self.model.config.road_length
        tolerance = 16 / track * self.model.config.road_length
        self.model.select_nearest(position, tolerance)
        self._update_inspector()

    def _tick(self):
        now = time.perf_counter()
        elapsed = min(0.12, max(0.0, now - self.last_tick))
        self.last_tick = now
        if self.running:
            self.model.update_config(
                mean_interval=self.mean_interval.get(),
                speed_distribution=self.distribution.get(),
                speed_min_kmh=self.speed_min.get(),
                speed_max_kmh=self.speed_max.get(),
                speed_mean_kmh=self.speed_mean.get(),
                speed_std_kmh=self.speed_std.get(),
                min_gap=self.min_gap.get(),
                max_gap=max(self.max_gap.get(), self.min_gap.get() + 0.5),
                acceleration=self.acceleration.get(),
                braking=self.braking.get(),
                forced_brake_duration=self.forced_duration.get(),
            )
            self.accumulator += elapsed
            while self.accumulator >= 1 / 60:
                self.model.step(1 / 60)
                self.accumulator -= 1 / 60
        self._update_view()
        self.after(16, self._tick)

    def _update_view(self):
        snapshot = self.model.snapshot()
        self.count_text.set(str(snapshot["count"]))
        self.speed_text.set(f"{snapshot['average_speed_kmh']:.0f} км/ч")
        self.queue_text.set(str(snapshot["queue_count"]))
        self.completed_text.set(str(snapshot["completed"]))
        self.jam_text.set(f"{snapshot['jam_duration']:.1f} с")
        seconds = int(snapshot["simulation_time"])
        self.clock_text.set(f"{seconds // 60:02d}:{seconds % 60:02d}")
        labels = {
            "paused": "Пауза",
            "free": "Свободный поток",
            "disturbed": "Волна торможения",
            "queue": "Пробка",
            "stable-jam": "Устойчивая пробка",
        }
        self.state_text.set(labels.get(snapshot["state"], "Готово") if self.running else "Пауза")
        self.jam_card.configure(bg="#28171d" if snapshot["stable_jam"] else SURFACE)
        for child in self.jam_card.winfo_children():
            child.configure(bg=self.jam_card.cget("bg"))
        if snapshot["simulation_time"] - self.last_history_sample >= 0.5:
            self.last_history_sample = snapshot["simulation_time"]
            self.history.append(
                {
                    "time": snapshot["simulation_time"],
                    "speed": snapshot["average_speed_kmh"],
                    "queue": snapshot["queue_count"],
                    "jam": snapshot["jam_condition"],
                    "stable": snapshot["stable_jam"],
                }
            )
            cutoff = max(0.0, snapshot["simulation_time"] - 122)
            self.history = [point for point in self.history if point["time"] >= cutoff]
        self._update_inspector()
        self._draw_road()
        self._draw_chart()

    def _update_inspector(self):
        car = self.model.inspected_car()
        if car is None:
            self.inspector_text.set("Нажмите на машину, чтобы увидеть её скорость")
            return
        states = {"cruise": "равномерно", "accelerating": "разгон", "braking": "торможение", "forced": "резкое торможение"}
        gap = "свободно" if car["gap_ahead"] is None else f"{car['gap_ahead']:.1f} м до лидера"
        self.inspector_text.set(
            f"Машина #{car['id']}  ·  {car['speed_kmh']:.1f} км/ч  ·  цель {car['desired_speed_kmh']:.1f} км/ч  ·  {states.get(car['state'], car['state'])}  ·  {gap}"
        )

    def _draw_road(self):
        canvas = self.canvas
        width = max(300, canvas.winfo_width())
        height = max(150, canvas.winfo_height())
        left = 28
        right = 28
        road_y = int(height * 0.55)
        road_top = road_y - 40
        road_bottom = road_y + 40
        track = width - left - right
        canvas.delete("all")
        canvas.create_rectangle(left, road_top, width - right, road_bottom, fill="#1d2b34", outline="")
        for x in range(left + 8, width - right - 8, 24):
            canvas.create_line(x, road_y, min(x + 12, width - right), road_y, fill="#61747c", width=2)
        canvas.create_text(left, road_top - 16, text="СТАРТ", anchor="w", fill=MUTED, font=("Segoe UI", 8, "bold"))
        canvas.create_text(width - right, road_top - 16, text=f"{self.model.config.road_length:.0f} М", anchor="e", fill=MUTED, font=("Segoe UI", 8, "bold"))
        positions = {}
        colors = {"cruise": BLUE, "accelerating": GREEN, "braking": RED, "forced": AMBER}
        for car in self.model.cars:
            x = left + car.position / self.model.config.road_length * track
            positions[car.identifier] = x
            if car.identifier == self.model.selected_id:
                canvas.create_oval(x - 10, road_y - 10, x + 10, road_y + 10, outline=AMBER, width=2)
            if car.identifier == self.model.inspected_id:
                canvas.create_oval(x - 14, road_y - 14, x + 14, road_y + 14, outline=CYAN, width=2)
            canvas.create_oval(x - 5, road_y - 5, x + 5, road_y + 5, fill=colors.get(car.state, BLUE), outline="")
        inspected = self.model.inspected_car()
        if inspected and inspected["id"] in positions:
            x = positions[inspected["id"]]
            text = f"#{inspected['id']}  {inspected['speed_kmh']:.0f} км/ч"
            box_x = max(10, min(width - 150, x - 65))
            box_y = road_y - 82
            canvas.create_line(x, road_y - 14, x, box_y + 28, fill=CYAN, width=1)
            canvas.create_rectangle(box_x, box_y, box_x + 140, box_y + 28, fill=SURFACE_3, outline=CYAN)
            canvas.create_text(box_x + 70, box_y + 14, text=text, fill=TEXT, font=("Segoe UI", 9, "bold"))
        if not self.model.cars:
            canvas.create_text(width / 2, road_y, text="Запустите моделирование", fill=MUTED, font=("Segoe UI", 10, "bold"))

    def _draw_chart(self):
        canvas = self.chart
        width = max(300, canvas.winfo_width())
        height = max(150, canvas.winfo_height())
        canvas.delete("all")
        left, right, top, bottom = 40, 35, 10, 25
        plot_width = width - left - right
        plot_height = height - top - bottom
        latest = self.history[-1]["time"] if self.history else 0
        end_time = max(120, latest)
        start_time = max(0, end_time - 120)
        visible = [point for point in self.history if point["time"] >= start_time]
        speed_max = max(40, math.ceil(max([point["speed"] for point in visible] or [0]) / 20) * 20)
        queue_max = max(10, math.ceil(max([point["queue"] for point in visible] or [0]) / 10) * 10)

        def x(value):
            return left + (value - start_time) / max(1, end_time - start_time) * plot_width

        def y_speed(value):
            return top + plot_height - value / speed_max * plot_height

        def y_queue(value):
            return top + plot_height - value / queue_max * plot_height

        for index in range(5):
            ratio = index / 4
            y = top + ratio * plot_height
            canvas.create_line(left, y, width - right, y, fill=LINE)
            canvas.create_text(left - 5, y, text=f"{speed_max * (1 - ratio):.0f}", anchor="e", fill=FAINT, font=("Consolas", 7))
            canvas.create_text(width - right + 5, y, text=f"{queue_max * (1 - ratio):.0f}", anchor="w", fill=FAINT, font=("Consolas", 7))
        for index in range(5):
            ratio = index / 4
            px = left + ratio * plot_width
            canvas.create_text(px, height - 8, text=f"{start_time + ratio * (end_time - start_time):.0f}с", fill=FAINT, font=("Consolas", 7))
        if len(visible) < 2:
            canvas.create_text(width / 2, height / 2, text="История появится после запуска", fill=MUTED, font=("Segoe UI", 9))
            return
        for previous, point in zip(visible, visible[1:]):
            if point["jam"]:
                canvas.create_rectangle(x(previous["time"]), top, x(point["time"]), top + plot_height, fill="#24191b" if point["stable"] else "#1c1c18", outline="")
        speed_points = [(x(point["time"]), y_speed(point["speed"])) for point in visible]
        queue_points = [(x(point["time"]), y_queue(point["queue"])) for point in visible]
        canvas.create_line(*sum(([px, py] for px, py in speed_points), []), fill=BLUE, width=2, smooth=True)
        canvas.create_line(*sum(([px, py] for px, py in queue_points), []), fill=AMBER, width=2, smooth=True)


class AStarTab(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.model = AStarModel()
        self.tool = tk.StringVar(value="start")
        self.rows = tk.IntVar(value=28)
        self.cols = tk.IntVar(value=42)
        self.seed = tk.IntVar(value=424242)
        self.obstacle = tk.DoubleVar(value=0.24)
        self.weighted = tk.DoubleVar(value=0.34)
        self.delay = tk.IntVar(value=18)
        self.diagonals = tk.BooleanVar(value=True)
        self.status_text = tk.StringVar(value="Готово")
        self.detail_text = tk.StringVar(value="Октильная эвристика, 8 направлений")
        self.visited_text = tk.StringVar(value="0")
        self.frontier_text = tk.StringVar(value="0")
        self.cost_text = tk.StringVar(value="—")
        self.last_step = time.perf_counter()
        self.pointer_down = False
        self.last_cell = None
        self._build_ui()
        self.after(8, self._tick)

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0, minsize=310)
        self.grid_rowconfigure(0, weight=1)
        main = tk.Frame(self, bg=BG)
        main.grid(row=0, column=0, sticky="nsew", padx=(14, 7), pady=14)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        heading = tk.Frame(main, bg=BG)
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        tk.Label(heading, text="A* НА ВЗВЕШЕННОЙ КАРТЕ", bg=BG, fg=CYAN, font=("Segoe UI", 9, "bold")).pack(side="left")
        tk.Label(heading, textvariable=self.detail_text, bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(side="right")

        canvas_frame = tk.Frame(main, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        canvas_frame.grid(row=1, column=0, sticky="nsew")
        canvas_frame.grid_columnconfigure(0, weight=1)
        canvas_frame.grid_rowconfigure(1, weight=1)
        tools = tk.Frame(canvas_frame, bg=SURFACE_2)
        tools.grid(row=0, column=0, sticky="ew")
        tool_items = [
            ("start", "A · Старт"),
            ("end", "B · Цель"),
            ("wall", "Стена"),
            ("terrain3", "Прох. 0,3"),
            ("terrain5", "Прох. 0,5"),
            ("terrain1", "Прох. 1,0"),
            ("erase", "Ластик"),
        ]
        for value, text in tool_items:
            tk.Radiobutton(
                tools,
                text=text,
                variable=self.tool,
                value=value,
                indicatoron=False,
                bg=SURFACE_2,
                fg=MUTED,
                selectcolor=SURFACE_3,
                activebackground=SURFACE_3,
                activeforeground=TEXT,
                relief="flat",
                padx=8,
                pady=7,
                font=("Segoe UI", 8, "bold"),
            ).pack(side="left", padx=2, pady=4)
        self.canvas = tk.Canvas(canvas_frame, bg="#0b1020", highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<ButtonPress-1>", self._pointer_start)
        self.canvas.bind("<B1-Motion>", self._pointer_move)
        self.canvas.bind("<ButtonRelease-1>", self._pointer_end)

        stats = tk.Frame(main, bg=BG)
        stats.grid(row=2, column=0, sticky="ew", pady=(9, 0))
        for column in range(4):
            stats.grid_columnconfigure(column, weight=1)
        self._stat(stats, 0, "СОСТОЯНИЕ", self.status_text)
        self._stat(stats, 1, "ИССЛЕДОВАНО", self.visited_text)
        self._stat(stats, 2, "ФРОНТ", self.frontier_text)
        self._stat(stats, 3, "СТОИМОСТЬ", self.cost_text, CYAN)

        sidebar = tk.Frame(self, bg=SURFACE, width=310, highlightbackground=LINE, highlightthickness=1)
        sidebar.grid(row=0, column=1, sticky="nsew", padx=(7, 14), pady=14)
        sidebar.grid_propagate(False)
        tk.Label(sidebar, text="АЛГОРИТМ", bg=SURFACE, fg=TEXT, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=14, pady=(14, 8))
        row = tk.Frame(sidebar, bg=SURFACE)
        row.pack(fill="x", padx=12)
        self.search_button = ttk.Button(row, text="Найти путь", command=self.toggle_search)
        self.search_button.pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(row, text="Один шаг", command=self.single_step).pack(side="left", fill="x", expand=True, padx=(4, 0))
        row = tk.Frame(sidebar, bg=SURFACE)
        row.pack(fill="x", padx=12, pady=(8, 12))
        ttk.Button(row, text="Очистить поиск", command=self.clear_search).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(row, text="Новая карта", command=self.generate).pack(side="left", fill="x", expand=True, padx=(4, 0))

        random_frame = tk.LabelFrame(sidebar, text="  СЛУЧАЙНАЯ КАРТА  ", bg=SURFACE, fg=MUTED, bd=1, relief="solid", font=("Segoe UI", 9, "bold"))
        random_frame.pack(fill="x", padx=12, pady=(0, 10))
        dimensions = tk.Frame(random_frame, bg=SURFACE)
        dimensions.pack(fill="x", padx=10, pady=(9, 5))
        self._entry_field(dimensions, "Строк", self.rows).pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._entry_field(dimensions, "Столбцов", self.cols).pack(side="left", fill="x", expand=True, padx=(4, 0))
        seed_row = tk.Frame(random_frame, bg=SURFACE)
        seed_row.pack(fill="x", padx=10, pady=5)
        self._entry_field(seed_row, "Seed", self.seed).pack(side="left", fill="x", expand=True, padx=(0, 5))
        ttk.Button(seed_row, text="Новый", command=self.new_seed).pack(side="right", pady=(17, 0))
        tk.Checkbutton(
            random_frame,
            text="8 направлений без срезания углов",
            variable=self.diagonals,
            command=self._change_directions,
            bg=SURFACE,
            fg=TEXT,
            selectcolor=SURFACE_3,
            activebackground=SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
        ).pack(anchor="w", padx=10, pady=5)
        LabeledScale(random_frame, "Непроходимые клетки", self.obstacle, 0, 0.48, lambda v: f"{v * 100:.0f}%", resolution=0.01).pack(fill="x", padx=10, pady=5)
        LabeledScale(random_frame, "Сложный рельеф", self.weighted, 0, 0.8, lambda v: f"{v * 100:.0f}%", resolution=0.01).pack(fill="x", padx=10, pady=5)
        LabeledScale(random_frame, "Задержка шага", self.delay, 8, 180, lambda v: f"{v:.0f} мс", resolution=1).pack(fill="x", padx=10, pady=(5, 9))

        file_frame = tk.LabelFrame(sidebar, text="  ТЕКСТОВАЯ КАРТА  ", bg=SURFACE, fg=MUTED, bd=1, relief="solid", font=("Segoe UI", 9, "bold"))
        file_frame.pack(fill="x", padx=12)
        tk.Label(file_frame, text="Пробел или . = 1,0 · цифра d = d/10 · 0 или # = стена", wraplength=265, justify="left", bg=SURFACE, fg=FAINT, font=("Segoe UI", 8)).pack(anchor="w", padx=10, pady=(9, 6))
        ttk.Button(file_frame, text="Загрузить .txt", command=self.load_file).pack(fill="x", padx=10, pady=4)
        row = tk.Frame(file_frame, bg=SURFACE)
        row.pack(fill="x", padx=10, pady=(4, 10))
        ttk.Button(row, text="Вставить текст", command=self.text_dialog).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(row, text="Сохранить", command=self.save_file).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def _stat(self, parent, column, title, variable, accent=None):
        frame = tk.Frame(parent, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        frame.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 4, 0), ipadx=6, ipady=6)
        tk.Label(frame, text=title, bg=SURFACE, fg=FAINT, font=("Segoe UI", 7, "bold")).pack(anchor="w", padx=8, pady=(5, 0))
        tk.Label(frame, textvariable=variable, bg=SURFACE, fg=accent or TEXT, font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=8, pady=(3, 5))

    def _entry_field(self, parent, text, variable):
        frame = tk.Frame(parent, bg=SURFACE)
        tk.Label(frame, text=text, bg=SURFACE, fg=MUTED, font=("Segoe UI", 8)).pack(anchor="w")
        ttk.Entry(frame, textvariable=variable).pack(fill="x", pady=(3, 0))
        return frame

    def generate(self):
        try:
            self.model.generate(
                self.rows.get(),
                self.cols.get(),
                self.obstacle.get(),
                self.weighted.get(),
                self.seed.get(),
                self.diagonals.get(),
            )
            self._update_stats()
            self._draw()
        except (ValueError, tk.TclError) as error:
            messagebox.showerror("Параметры карты", str(error), parent=self)

    def new_seed(self):
        self.seed.set(random.SystemRandom().randrange(0, 2**32))
        self.generate()

    def _change_directions(self):
        self.model.set_allow_diagonals(self.diagonals.get())
        self._update_stats()
        self._draw()

    def toggle_search(self):
        if self.model.status in {"running", "paused"}:
            self.model.pause_resume()
        else:
            if not self.model.start_search():
                messagebox.showwarning("A*", "Задайте проходимые точки старта и цели", parent=self)
        self._update_stats()

    def single_step(self):
        if not self.model._valid_endpoints():
            messagebox.showwarning("A*", "Задайте проходимые точки старта и цели", parent=self)
            return
        self.model.step()
        self._update_stats()
        self._draw()

    def clear_search(self):
        self.model.clear_search()
        self._update_stats()
        self._draw()

    def _tick(self):
        now = time.perf_counter()
        if self.model.status == "running" and (now - self.last_step) * 1000 >= self.delay.get():
            self.last_step = now
            self.model.step()
            self._update_stats()
            self._draw()
        elif self.canvas.winfo_width() > 1:
            self._draw()
        self.after(16, self._tick)

    def _pointer_start(self, event):
        self.pointer_down = True
        self.last_cell = None
        self._paint(event.x, event.y)

    def _pointer_move(self, event):
        if self.pointer_down:
            self._paint(event.x, event.y)

    def _pointer_end(self, _event):
        self.pointer_down = False
        self.last_cell = None

    def _paint(self, x, y):
        geometry = self._grid_geometry()
        cell_width, cell_height, offset_x, offset_y = geometry
        column = int((x - offset_x) / cell_width)
        row = int((y - offset_y) / cell_height)
        cell = row, column
        if cell == self.last_cell:
            return
        if self.model.set_tool_at(row, column, self.tool.get()):
            self.last_cell = cell
            self._update_stats()
            self._draw()

    def _grid_geometry(self):
        width = max(240, self.canvas.winfo_width())
        height = max(180, self.canvas.winfo_height())
        cell_width = width / max(1, self.model.cols)
        cell_height = height / max(1, self.model.rows)
        return cell_width, cell_height, 0.0, 0.0

    def _draw(self):
        canvas = self.canvas
        canvas.delete("all")
        cell_width, cell_height, offset_x, offset_y = self._grid_geometry()
        path_set = set(self.model.path)
        for row in range(self.model.rows):
            for column in range(self.model.cols):
                value = self.model.grid[row][column]
                cell = row, column
                if value <= 0:
                    color = "#05070d"
                else:
                    base = int(36 + value * 77)
                    color = f"#{base:02x}{min(255, base + 11):02x}{min(255, base + 18):02x}"
                if cell in self.model._closed:
                    color = "#17617a"
                elif cell in self.model._open:
                    color = "#796917"
                if cell in path_set:
                    color = PURPLE
                x1 = offset_x + column * cell_width
                y1 = offset_y + row * cell_height
                x2 = x1 + cell_width
                y2 = y1 + cell_height
                canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="#15232d", width=1)
                if 0 < value < 0.999 and min(cell_width, cell_height) >= 16:
                    canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=str(round(value * 10)), fill=TEXT, font=("Segoe UI", 7, "bold"))
        if self.model.current and self.model.status != "success":
            row, column = self.model.current
            x = offset_x + (column + 0.5) * cell_width
            y = offset_y + (row + 0.5) * cell_height
            radius = max(2, min(cell_width, cell_height) * 0.2)
            canvas.create_oval(x - radius, y - radius, x + radius, y + radius, fill=TEXT, outline="")
        self._draw_endpoint(self.model.start, "A", GREEN, cell_width, cell_height)
        self._draw_endpoint(self.model.end, "B", RED, cell_width, cell_height)

    def _draw_endpoint(self, cell, label, color, cell_width, cell_height):
        if cell is None:
            return
        row, column = cell
        x = (column + 0.5) * cell_width
        y = (row + 0.5) * cell_height
        radius = max(4, min(cell_width, cell_height) * 0.34)
        self.canvas.create_oval(x - radius, y - radius, x + radius, y + radius, fill=color, outline="")
        if radius >= 7:
            self.canvas.create_text(x, y, text=label, fill="#ffffff", font=("Segoe UI", 8, "bold"))

    def _update_stats(self):
        snapshot = self.model.snapshot()
        labels = {"idle": "Готово", "running": "Идёт поиск", "paused": "Пауза", "success": "Путь найден", "no-path": "Пути нет"}
        self.status_text.set(labels.get(snapshot["status"], snapshot["status"]))
        self.visited_text.set(str(snapshot["visited"]))
        self.frontier_text.set(str(snapshot["frontier"]))
        if snapshot["path_cost"] is None:
            self.cost_text.set("—")
        else:
            self.cost_text.set(f"{snapshot['path_cost']:.2f} · {snapshot['path_length']} шагов")
        self.detail_text.set("Октильная эвристика, 8 направлений" if snapshot["allow_diagonals"] else "Манхэттенская эвристика, 4 направления")
        self.search_button.configure(text="Пауза" if snapshot["status"] == "running" else "Продолжить" if snapshot["status"] == "paused" else "Найти путь")

    def load_file(self):
        path = filedialog.askopenfilename(parent=self, title="Загрузить карту", filetypes=(("Текстовые карты", "*.txt"), ("Все файлы", "*.*")))
        if not path:
            return
        try:
            self.model.load_text(Path(path).read_text(encoding="utf-8"))
            self.rows.set(self.model.rows)
            self.cols.set(self.model.cols)
            self._update_stats()
            self._draw()
        except (OSError, UnicodeError, ValueError) as error:
            messagebox.showerror("Загрузка карты", str(error), parent=self)

    def save_file(self):
        path = filedialog.asksaveasfilename(parent=self, title="Сохранить карту", defaultextension=".txt", filetypes=(("Текстовые карты", "*.txt"),))
        if not path:
            return
        try:
            Path(path).write_text(self.model.export_text(), encoding="utf-8")
        except OSError as error:
            messagebox.showerror("Сохранение карты", str(error), parent=self)

    def text_dialog(self):
        dialog = tk.Toplevel(self)
        dialog.title("Текстовая карта")
        dialog.geometry("650x470")
        dialog.configure(bg=BG)
        dialog.transient(self.winfo_toplevel())
        text = tk.Text(dialog, bg=SURFACE, fg=TEXT, insertbackground=TEXT, font=("Consolas", 10), undo=True)
        text.pack(fill="both", expand=True, padx=14, pady=14)
        text.insert("1.0", self.model.export_text())
        buttons = tk.Frame(dialog, bg=BG)
        buttons.pack(fill="x", padx=14, pady=(0, 14))
        ttk.Button(buttons, text="Отмена", command=dialog.destroy).pack(side="right")

        def apply():
            try:
                self.model.load_text(text.get("1.0", "end-1c"))
                self.rows.set(self.model.rows)
                self.cols.set(self.model.cols)
                self._update_stats()
                self._draw()
                dialog.destroy()
            except ValueError as error:
                messagebox.showerror("Текстовая карта", str(error), parent=dialog)

        ttk.Button(buttons, text="Применить", command=apply, style="Accent.TButton").pack(side="right", padx=(0, 8))


class RoadLab(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Дорожная лаборатория — пробка и A*")
        self.geometry("1450x900")
        self.minsize(1050, 720)
        self.configure(bg=BG_DEEP)
        self._style()
        header = tk.Frame(self, bg=BG_DEEP)
        header.pack(fill="x", padx=18, pady=(14, 8))
        tk.Label(header, text="ДОРОЖНАЯ ЛАБОРАТОРИЯ", bg=BG_DEEP, fg=TEXT, font=("Segoe UI", 20, "bold")).pack(side="left")
        tk.Label(header, text="Имитационное моделирование · Python / tkinter", bg=BG_DEEP, fg=MUTED, font=("Segoe UI", 9)).pack(side="right", pady=(8, 0))
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.traffic = TrafficTab(self.notebook)
        self.astar = AStarTab(self.notebook)
        self.notebook.add(self.traffic, text="  Пробка  ")
        self.notebook.add(self.astar, text="  Поиск A*  ")
        self.bind("<Return>", self._enter)
        self.bind("<Control-r>", self._random_map)

    def _style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=SURFACE, foreground=TEXT, fieldbackground=SURFACE_2, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, font=("Segoe UI", 9))
        style.configure("TButton", background=SURFACE_3, foreground=TEXT, borderwidth=1, padding=(9, 7))
        style.map("TButton", background=[("active", "#1c3440"), ("pressed", "#172b35")])
        style.configure("Accent.TButton", background="#157f75", foreground="#ffffff")
        style.configure("Danger.TButton", background="#5c2630", foreground="#ffe6e9")
        style.configure("TNotebook", background=BG_DEEP, borderwidth=0)
        style.configure("TNotebook.Tab", background=SURFACE, foreground=MUTED, padding=(18, 9), borderwidth=0)
        style.map("TNotebook.Tab", background=[("selected", SURFACE_3)], foreground=[("selected", TEXT)])
        style.configure("TScale", background=SURFACE, troughcolor=SURFACE_3)
        style.configure("TEntry", fieldbackground=SURFACE_2, foreground=TEXT, insertcolor=TEXT, padding=6)
        style.configure("TCombobox", fieldbackground=SURFACE_2, foreground=TEXT, padding=5)

    def _enter(self, event):
        if isinstance(event.widget, (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text)):
            return
        if self.notebook.index("current") == 1:
            self.astar.toggle_search()

    def _random_map(self, _event):
        if self.notebook.index("current") == 1:
            self.astar.new_seed()


if __name__ == "__main__":
    RoadLab().mainloop()
