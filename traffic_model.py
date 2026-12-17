from __future__ import annotations

from dataclasses import dataclass
import math
import random


@dataclass(slots=True)
class TrafficConfig:
    road_length: float = 1000.0
    mean_interval: float = 0.75
    speed_distribution: str = "normal"
    speed_min_kmh: float = 55.0
    speed_max_kmh: float = 90.0
    speed_mean_kmh: float = 72.0
    speed_std_kmh: float = 9.0
    min_gap: float = 24.0
    max_gap: float = 52.0
    acceleration: float = 1.1
    braking: float = 3.2
    forced_brake_duration: float = 4.0
    seed: int = 11873
    stable_queue_min: int = 10
    stable_speed_max_kmh: float = 15.0
    stable_duration: float = 20.0


@dataclass(slots=True)
class Car:
    identifier: int
    position: float
    speed: float
    desired_speed: float
    length: float = 4.5
    state: str = "cruise"
    following_brake: bool = False
    forced_remaining: float = 0.0
    acceleration: float = 0.0


class TrafficSimulation:
    def __init__(self, config: TrafficConfig | None = None):
        self.config = config or TrafficConfig()
        self.cars: list[Car] = []
        self.generated = 0
        self.completed = 0
        self.selected_id: int | None = None
        self.inspected_id: int | None = None
        self.simulation_time = 0.0
        self.jam_duration = 0.0
        self.jam_condition = False
        self.stable_jam = False
        self.stable_jam_since: float | None = None
        self.max_queue_count = 0
        self._next_id = 0
        self._rng = random.Random(self.config.seed)
        self._next_arrival = min(0.35, self._sample_arrival())

    def reset(self, config: TrafficConfig | None = None) -> None:
        if config is not None:
            self.config = config
        self.cars.clear()
        self.generated = 0
        self.completed = 0
        self.selected_id = None
        self.inspected_id = None
        self.simulation_time = 0.0
        self.jam_duration = 0.0
        self.jam_condition = False
        self.stable_jam = False
        self.stable_jam_since = None
        self.max_queue_count = 0
        self._next_id = 0
        self._rng = random.Random(self.config.seed)
        self._next_arrival = min(0.35, self._sample_arrival())

    def update_config(self, **values: float | str | int) -> None:
        previous_interval = self.config.mean_interval
        previous_seed = self.config.seed
        for name, value in values.items():
            if hasattr(self.config, name):
                setattr(self.config, name, value)
        self._validate_config()
        if self.config.seed != previous_seed:
            self._rng = random.Random(self.config.seed)
        if self.config.mean_interval != previous_interval:
            self._next_arrival = min(self._next_arrival, self._sample_arrival())

    def step(self, dt: float) -> None:
        dt = max(0.0, min(float(dt), 0.25))
        if dt == 0:
            return
        self.simulation_time += dt
        self._next_arrival -= dt
        if self._next_arrival <= 0 and self._try_spawn():
            self._next_arrival = self._sample_arrival()

        self.cars.sort(key=lambda car: car.position)
        cfg = self.config

        for index in range(len(self.cars) - 1, -1, -1):
            car = self.cars[index]
            leader = self.cars[index + 1] if index < len(self.cars) - 1 else None
            gap = leader.position - car.position - leader.length if leader else math.inf
            applied = 0.0

            if car.forced_remaining > 0:
                car.forced_remaining = max(0.0, car.forced_remaining - dt)
                applied = -max(7.5, cfg.braking * 2.4)
                car.state = "forced"
                if car.forced_remaining == 0 and self.selected_id == car.identifier:
                    self.selected_id = None
            else:
                if leader and gap <= cfg.min_gap:
                    car.following_brake = True
                if car.following_brake and (leader is None or car.speed <= leader.speed + 0.08):
                    car.following_brake = False

                if car.following_brake:
                    applied = -cfg.braking
                    car.state = "braking"
                elif (leader is None or gap >= cfg.max_gap) and car.speed < car.desired_speed - 0.12:
                    applied = cfg.acceleration
                    car.state = "accelerating"
                elif car.speed > car.desired_speed + 0.2:
                    applied = -min(0.45, cfg.braking * 0.18)
                    car.state = "braking"
                else:
                    car.state = "cruise"

            car.acceleration = applied
            car.speed = max(0.0, car.speed + applied * dt)
            if applied > 0:
                car.speed = min(car.speed, car.desired_speed)

        for index in range(len(self.cars) - 1, -1, -1):
            car = self.cars[index]
            car.position += car.speed * dt
            leader = self.cars[index + 1] if index < len(self.cars) - 1 else None
            if leader:
                limit = leader.position - leader.length - 0.6
                if car.position > limit:
                    car.position = limit
                    car.speed = min(car.speed, leader.speed)
                    if car.forced_remaining <= 0:
                        car.following_brake = True
                        car.state = "braking"

        before = len(self.cars)
        self.cars = [car for car in self.cars if car.position < cfg.road_length]
        self.completed += before - len(self.cars)

        identifiers = {car.identifier for car in self.cars}
        if self.selected_id not in identifiers:
            self.selected_id = None
        if self.inspected_id not in identifiers:
            self.inspected_id = None

        metrics = self._metrics()
        self.max_queue_count = max(self.max_queue_count, metrics[1])
        self.jam_condition = (
            metrics[1] >= cfg.stable_queue_min
            and metrics[0] < cfg.stable_speed_max_kmh
        )
        if self.jam_condition:
            self.jam_duration += dt
            if self.jam_duration >= cfg.stable_duration - 1e-9:
                if not self.stable_jam:
                    self.stable_jam_since = max(0.0, self.simulation_time - self.jam_duration)
                self.stable_jam = True
        else:
            self.jam_duration = 0.0
            self.stable_jam = False
            self.stable_jam_since = None

    def trigger_brake(self) -> int | None:
        if not self.cars:
            return None
        middle = self.config.road_length / 2
        selected = min(self.cars, key=lambda car: abs(car.position - middle))
        for car in self.cars:
            car.forced_remaining = 0.0
        selected.forced_remaining = self.config.forced_brake_duration
        selected.following_brake = False
        selected.state = "forced"
        self.selected_id = selected.identifier
        return selected.identifier

    def select_nearest(self, road_position: float, tolerance: float) -> dict[str, float | int | str | None] | None:
        nearest = None
        distance = max(0.0, tolerance)
        for car in self.cars:
            current = abs(car.position - road_position)
            if current <= distance:
                nearest = car
                distance = current
        self.inspected_id = nearest.identifier if nearest else None
        return self.inspected_car()

    def clear_inspection(self) -> None:
        self.inspected_id = None

    def inspected_car(self) -> dict[str, float | int | str | None] | None:
        selected = next((car for car in self.cars if car.identifier == self.inspected_id), None)
        if selected is None:
            return None
        leader = min(
            (car for car in self.cars if car.position > selected.position),
            key=lambda car: car.position,
            default=None,
        )
        gap = max(0.0, leader.position - selected.position - leader.length) if leader else None
        return {
            "id": selected.identifier,
            "speed_kmh": selected.speed * 3.6,
            "speed_ms": selected.speed,
            "desired_speed_kmh": selected.desired_speed * 3.6,
            "state": selected.state,
            "position": selected.position,
            "gap_ahead": gap,
        }

    def snapshot(self) -> dict[str, float | int | bool | str | None | dict]:
        average_speed, queue_count, braking_count = self._metrics()
        state = "paused"
        if self.stable_jam:
            state = "stable-jam"
        elif queue_count >= 3:
            state = "queue"
        elif braking_count:
            state = "disturbed"
        elif self.cars:
            state = "free"
        return {
            "count": len(self.cars),
            "queue_count": queue_count,
            "braking_count": braking_count,
            "average_speed_kmh": average_speed,
            "generated": self.generated,
            "completed": self.completed,
            "state": state,
            "simulation_time": self.simulation_time,
            "jam_condition": self.jam_condition,
            "jam_duration": self.jam_duration,
            "stable_jam": self.stable_jam,
            "stable_jam_since": self.stable_jam_since,
            "max_queue_count": self.max_queue_count,
            "selected_car": self.inspected_car(),
        }

    def _metrics(self) -> tuple[float, int, int]:
        if not self.cars:
            return 0.0, 0, 0
        average = sum(car.speed for car in self.cars) / len(self.cars) * 3.6
        queue = sum(1 for car in self.cars if car.speed < 5.0 or car.state == "forced")
        braking = sum(1 for car in self.cars if car.state in {"braking", "forced"})
        return average, queue, braking

    def _sample_arrival(self) -> float:
        return self._rng.expovariate(1.0 / max(0.25, self.config.mean_interval))

    def _sample_desired_speed(self) -> float:
        cfg = self.config
        if cfg.speed_distribution == "uniform":
            speed = self._rng.uniform(cfg.speed_min_kmh, cfg.speed_max_kmh)
        else:
            speed = self._rng.gauss(cfg.speed_mean_kmh, cfg.speed_std_kmh)
        speed = max(cfg.speed_min_kmh, min(cfg.speed_max_kmh, speed))
        return speed / 3.6

    def _try_spawn(self) -> bool:
        first = min(self.cars, key=lambda car: car.position, default=None)
        clearance = self.config.min_gap + 5.5
        if first and first.position < clearance:
            return False
        desired = self._sample_desired_speed()
        speed = desired
        if first:
            speed = min(desired, first.speed, max(3.0, (first.position - 4.5) / 1.5))
        self._next_id += 1
        self.cars.append(Car(self._next_id, 0.0, max(0.0, speed), desired))
        self.generated += 1
        return True

    def _validate_config(self) -> None:
        cfg = self.config
        cfg.road_length = max(100.0, float(cfg.road_length))
        cfg.mean_interval = max(0.25, float(cfg.mean_interval))
        cfg.speed_min_kmh = max(1.0, float(cfg.speed_min_kmh))
        cfg.speed_max_kmh = max(cfg.speed_min_kmh, float(cfg.speed_max_kmh))
        cfg.speed_mean_kmh = max(cfg.speed_min_kmh, min(cfg.speed_max_kmh, float(cfg.speed_mean_kmh)))
        cfg.speed_std_kmh = max(0.1, float(cfg.speed_std_kmh))
        cfg.min_gap = max(1.0, float(cfg.min_gap))
        cfg.max_gap = max(cfg.min_gap + 0.5, float(cfg.max_gap))
        cfg.acceleration = max(0.05, float(cfg.acceleration))
        cfg.braking = max(0.1, float(cfg.braking))
        cfg.forced_brake_duration = max(0.5, float(cfg.forced_brake_duration))
        cfg.seed = int(cfg.seed) & 0xFFFFFFFF
