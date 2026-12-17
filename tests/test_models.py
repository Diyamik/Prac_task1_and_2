from __future__ import annotations

import math
from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astar_model import AStarModel
from traffic_model import Car, TrafficConfig, TrafficSimulation


class AStarTests(unittest.TestCase):
    def test_weighted_optimal_path(self):
        model = AStarModel()
        model.load_text("S1E\n...")
        model.set_allow_diagonals(False)
        self.assertEqual(model.run_to_end(), "success")
        self.assertAlmostEqual(model.path_cost, 4.0)

    def test_no_path(self):
        model = AStarModel()
        model.load_text("S0E")
        self.assertEqual(model.run_to_end(), "no-path")

    def test_passability_parser(self):
        model = AStarModel()
        model.load_text("S39\n..E")
        self.assertEqual(model.grid[0][1], 0.3)
        self.assertEqual(model.grid[0][2], 0.9)
        self.assertEqual(model.grid[1][0], 1.0)
        with self.assertRaises(ValueError):
            model.load_text("S..\n..E.")

    def test_diagonal_and_corner_rule(self):
        model = AStarModel()
        model.load_text("S.\n.E")
        model.set_allow_diagonals(True)
        self.assertEqual(model.run_to_end(), "success")
        self.assertAlmostEqual(model.path_cost, math.sqrt(2))
        model.load_text("S0\n0E")
        model.set_allow_diagonals(True)
        self.assertEqual(model.run_to_end(), "no-path")

    def test_seed_reproducibility(self):
        first = AStarModel()
        second = AStarModel()
        third = AStarModel()
        first.generate(seed=1204)
        second.generate(seed=1204)
        third.generate(seed=1205)
        self.assertEqual(first.grid, second.grid)
        self.assertNotEqual(first.grid, third.grid)


class TrafficTests(unittest.TestCase):
    def test_collision_invariant(self):
        config = TrafficConfig(mean_interval=0.35, min_gap=18, max_gap=45, seed=77)
        model = TrafficSimulation(config)
        for _ in range(60 * 90):
            model.step(1 / 60)
            ordered = sorted(model.cars, key=lambda car: car.position)
            for follower, leader in zip(ordered, ordered[1:]):
                self.assertLessEqual(follower.position, leader.position - leader.length - 0.6 + 1e-8)

    def test_stable_jam_threshold(self):
        config = TrafficConfig(mean_interval=1000, stable_duration=20)
        model = TrafficSimulation(config)
        model._next_arrival = 10000
        model.cars = [Car(index + 1, 100 + index * 10, 0.0, 0.0) for index in range(10)]
        for _ in range(60 * 19):
            model.step(1 / 60)
        self.assertFalse(model.stable_jam)
        for _ in range(61):
            model.step(1 / 60)
        self.assertTrue(model.stable_jam)

    def test_car_inspection(self):
        model = TrafficSimulation()
        model.cars = [Car(8, 400, 20, 25)]
        selected = model.select_nearest(401, 5)
        self.assertEqual(selected["id"], 8)
        self.assertAlmostEqual(selected["speed_kmh"], 72)


if __name__ == "__main__":
    unittest.main()
