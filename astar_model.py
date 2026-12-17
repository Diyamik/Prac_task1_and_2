from __future__ import annotations

import heapq
import math
import random


class AStarModel:
    def __init__(self) -> None:
        self.grid: list[list[float]] = []
        self.rows = 0
        self.cols = 0
        self.start: tuple[int, int] | None = None
        self.end: tuple[int, int] | None = None
        self.seed = 424242
        self.allow_diagonals = True
        self.status = "idle"
        self.visited_count = 0
        self.frontier_count = 0
        self.steps = 0
        self.current: tuple[int, int] | None = None
        self.path: list[tuple[int, int]] = []
        self.path_cost: float | None = None
        self._heap: list[tuple[float, float, int, tuple[int, int]]] = []
        self._serial = 0
        self._g_score: dict[tuple[int, int], float] = {}
        self._came_from: dict[tuple[int, int], tuple[int, int]] = {}
        self._closed: set[tuple[int, int]] = set()
        self._open: set[tuple[int, int]] = set()
        self.generate()

    def generate(
        self,
        rows: int = 28,
        cols: int = 42,
        obstacle_probability: float = 0.24,
        weighted_probability: float = 0.34,
        seed: int | None = None,
        allow_diagonals: bool | None = None,
    ) -> None:
        self.rows = max(8, min(100, int(rows)))
        self.cols = max(8, min(160, int(cols)))
        obstacle_probability = max(0.0, min(0.72, float(obstacle_probability)))
        weighted_probability = max(0.0, min(1.0, float(weighted_probability)))
        if seed is not None:
            self.seed = int(seed) & 0xFFFFFFFF
        if allow_diagonals is not None:
            self.allow_diagonals = bool(allow_diagonals)
        rng = random.Random(self.seed)
        self.grid = []
        for _ in range(self.rows):
            row = []
            for _ in range(self.cols):
                if rng.random() < obstacle_probability:
                    row.append(0.0)
                elif rng.random() < weighted_probability:
                    row.append(rng.randint(1, 9) / 10)
                else:
                    row.append(1.0)
            self.grid.append(row)
        middle = self.rows // 2
        self.start = middle, 1
        self.end = middle, self.cols - 2
        for column in range(min(3, self.cols)):
            self.grid[middle][column] = 1.0
            self.grid[middle][self.cols - 1 - column] = 1.0
        self.clear_search()

    def load_text(self, text: str) -> None:
        normalized = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        lines = normalized.split("\n")
        while len(lines) > 1 and lines[-1] == "":
            lines.pop()
        if not lines or not lines[0]:
            raise ValueError("Карта пуста")
        width = len(lines[0])
        if any(len(line) != width for line in lines):
            raise ValueError("Все строки карты должны иметь одинаковую длину")
        if len(lines) > 200 or width > 300:
            raise ValueError("Максимальный размер карты 200 × 300")

        parsed: list[list[float]] = []
        start = None
        end = None
        for row_index, line in enumerate(lines):
            parsed_row = []
            for column_index, character in enumerate(line):
                if character in {" ", "."}:
                    value = 1.0
                elif character in {"0", "#"}:
                    value = 0.0
                elif "1" <= character <= "9":
                    value = int(character) / 10
                elif character in {"S", "A", "Н"}:
                    if start is not None:
                        raise ValueError("В карте может быть только одна точка старта")
                    start = row_index, column_index
                    value = 1.0
                elif character in {"E", "G", "К"}:
                    if end is not None:
                        raise ValueError("В карте может быть только одна конечная точка")
                    end = row_index, column_index
                    value = 1.0
                else:
                    raise ValueError(
                        f"Недопустимый символ {character!r}: строка {row_index + 1}, столбец {column_index + 1}"
                    )
                parsed_row.append(value)
            parsed.append(parsed_row)

        passable = [
            (row, column)
            for row in range(len(parsed))
            for column in range(width)
            if parsed[row][column] > 0
        ]
        if len(passable) < 2:
            raise ValueError("Для маршрута нужны хотя бы две проходимые клетки")
        self.grid = parsed
        self.rows = len(parsed)
        self.cols = width
        self.start = start or passable[0]
        self.end = end or passable[-1]
        if self.start == self.end:
            self.end = next(cell for cell in reversed(passable) if cell != self.start)
        self.clear_search()

    def export_text(self) -> str:
        lines = []
        for row in range(self.rows):
            characters = []
            for column in range(self.cols):
                cell = row, column
                value = self.grid[row][column]
                if cell == self.start:
                    characters.append("S")
                elif cell == self.end:
                    characters.append("E")
                elif value <= 0:
                    characters.append("0")
                elif value >= 0.999:
                    characters.append(" ")
                else:
                    characters.append(str(max(1, min(9, round(value * 10)))))
            lines.append("".join(characters))
        return "\n".join(lines)

    def set_allow_diagonals(self, value: bool) -> None:
        value = bool(value)
        if value != self.allow_diagonals:
            self.allow_diagonals = value
            self.clear_search()

    def set_tool_at(self, row: int, column: int, tool: str) -> bool:
        if not (0 <= row < self.rows and 0 <= column < self.cols):
            return False
        cell = row, column
        if tool == "start":
            if self.grid[row][column] <= 0:
                self.grid[row][column] = 1.0
            self.start = cell
        elif tool == "end":
            if self.grid[row][column] <= 0:
                self.grid[row][column] = 1.0
            self.end = cell
        elif tool == "wall":
            if cell in {self.start, self.end}:
                return False
            self.grid[row][column] = 0.0
        elif tool == "terrain1":
            self.grid[row][column] = 1.0
        elif tool == "terrain3":
            self.grid[row][column] = 0.3
        elif tool == "terrain5":
            self.grid[row][column] = 0.5
        elif tool == "erase":
            self.grid[row][column] = 1.0
            if self.start == cell:
                self.start = None
            if self.end == cell:
                self.end = None
        else:
            return False
        self.clear_search()
        return True

    def clear_search(self) -> None:
        self.status = "idle"
        self.visited_count = 0
        self.frontier_count = 0
        self.steps = 0
        self.current = None
        self.path = []
        self.path_cost = None
        self._heap = []
        self._serial = 0
        self._g_score = {}
        self._came_from = {}
        self._closed = set()
        self._open = set()

    def start_search(self) -> bool:
        if not self._valid_endpoints():
            return False
        self.clear_search()
        self.status = "running"
        self._g_score[self.start] = 0.0
        self._push(self.start, self._heuristic(self.start), 0.0)
        self._open.add(self.start)
        self.frontier_count = 1
        return True

    def pause_resume(self) -> str:
        if self.status == "running":
            self.status = "paused"
        elif self.status == "paused":
            self.status = "running"
        else:
            self.start_search()
        return self.status

    def step(self) -> str:
        if self.status in {"idle", "success", "no-path"}:
            if not self.start_search():
                return self.status
            self.status = "paused"
        if self.status not in {"running", "paused"}:
            return self.status

        node = self._pop_valid()
        if node is None:
            self.status = "no-path"
            self.frontier_count = 0
            return self.status

        self.current = node
        self._open.discard(node)
        self.frontier_count = len(self._open)
        if node == self.end:
            self._finish_success(node)
            return self.status

        self._closed.add(node)
        self.visited_count += 1
        self.steps += 1
        row, column = node
        for next_row, next_column, length in self._neighbors(row, column):
            next_cell = next_row, next_column
            if next_cell in self._closed:
                continue
            passability = self.grid[next_row][next_column]
            tentative = self._g_score[node] + length / passability
            if tentative < self._g_score.get(next_cell, math.inf):
                self._g_score[next_cell] = tentative
                self._came_from[next_cell] = node
                self._push(next_cell, tentative + self._heuristic(next_cell), tentative)
                self._open.add(next_cell)
        self.frontier_count = len(self._open)
        if not self._heap and not self._open:
            self.status = "no-path"
        return self.status

    def run_to_end(self, limit: int = 1_000_000) -> str:
        if self.status not in {"running", "paused"} and not self.start_search():
            return self.status
        self.status = "running"
        for _ in range(limit):
            if self.status != "running":
                break
            self.step()
        return self.status

    def snapshot(self) -> dict[str, int | float | str | bool | None]:
        return {
            "status": self.status,
            "rows": self.rows,
            "cols": self.cols,
            "visited": self.visited_count,
            "frontier": self.frontier_count,
            "path_length": len(self.path) - 1 if self.path else None,
            "path_cost": self.path_cost,
            "steps": self.steps,
            "seed": self.seed,
            "allow_diagonals": self.allow_diagonals,
        }

    def _valid_endpoints(self) -> bool:
        if self.start is None or self.end is None:
            return False
        return self.grid[self.start[0]][self.start[1]] > 0 and self.grid[self.end[0]][self.end[1]] > 0

    def _push(self, cell: tuple[int, int], score: float, distance: float) -> None:
        self._serial += 1
        heapq.heappush(self._heap, (score, -distance, self._serial, cell))

    def _pop_valid(self) -> tuple[int, int] | None:
        while self._heap:
            _, negative_distance, _, cell = heapq.heappop(self._heap)
            if cell in self._closed:
                continue
            if -negative_distance > self._g_score.get(cell, math.inf) + 1e-12:
                continue
            return cell
        return None

    def _neighbors(self, row: int, column: int):
        directions = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        if self.allow_diagonals:
            directions.extend([(1, 1), (1, -1), (-1, 1), (-1, -1)])
        for delta_row, delta_column in directions:
            next_row = row + delta_row
            next_column = column + delta_column
            if not (0 <= next_row < self.rows and 0 <= next_column < self.cols):
                continue
            if self.grid[next_row][next_column] <= 0:
                continue
            diagonal = delta_row != 0 and delta_column != 0
            if diagonal and (
                self.grid[row][next_column] <= 0
                or self.grid[next_row][column] <= 0
            ):
                continue
            yield next_row, next_column, math.sqrt(2) if diagonal else 1.0

    def _heuristic(self, cell: tuple[int, int]) -> float:
        if self.end is None:
            return 0.0
        delta_row = abs(cell[0] - self.end[0])
        delta_column = abs(cell[1] - self.end[1])
        if not self.allow_diagonals:
            return delta_row + delta_column
        diagonal = min(delta_row, delta_column)
        straight = max(delta_row, delta_column) - diagonal
        return diagonal * math.sqrt(2) + straight

    def _finish_success(self, cell: tuple[int, int]) -> None:
        reverse = [cell]
        while cell in self._came_from:
            cell = self._came_from[cell]
            reverse.append(cell)
        self.path = list(reversed(reverse))
        self.path_cost = self._g_score[self.end]
        self.status = "success"
        self.frontier_count = len(self._open)
