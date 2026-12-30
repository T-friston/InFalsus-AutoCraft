import unittest

from PIL import Image

from craft.automatic import available_tasks, exploration_issue, matches, next_mastery
from craft.model import BOARDS, TASKS, cells, evaluate, levels, passes, project, route
from craft.vision import board_score, check_board


class QueueChecks(unittest.TestCase):
    def test_recipe_title_under_mouse_still_needs_icon_and_toolbar(self):
        im = Image.new("RGB", (1280, 720))
        im.paste("white", (305, 16, 396, 42))
        im.paste("black", (339, 18, 361, 39))
        im.paste("white", (35, 81, 121, 108))
        im.paste("white", (726, 619, 774, 665))
        self.assertFalse(matches(im, "大卡片"))
        im.paste("white", (262, 20, 279, 39))
        self.assertTrue(matches(im, "大卡片"))
        im.paste("black", (726, 619, 774, 665))
        self.assertFalse(matches(im, "大卡片"))

    def test_triggered_challenge_with_no_stats_cannot_be_crafted(self):
        old = [["p1", 0, 5], ["p1", 0, -1], ["p2", 0, 0], ["p3", 0, 3], ["p6", 0, 1]]
        stats, _, _ = evaluate(10, old)
        self.assertEqual(stats["slots"], 1)
        self.assertFalse(passes("10.1", stats))
        stats, needed, _ = evaluate(10, TASKS["10.1"]["plan"])
        self.assertTrue(passes("10.1", stats))
        self.assertEqual((stats["atk"], stats["def"]), (100, 400))
        self.assertEqual(needed, (5, 0, 1, 0))
        self.assertEqual(levels(10, set()), [8, 0, 1, 0])

    def test_first_infusion_uses_only_initial_colours(self):
        for key, palette in zip(
            ("7.1", "8.1", "9.1", "10.1", "11.1"), ("rp", "gy", "bg", "pb", "yr")
        ):
            with self.subTest(key=key):
                self.assertTrue({m[0][0] for m in TASKS[key]["plan"]} <= set(palette))

    def test_fog_does_not_award_skipped_tasks_skills(self):
        done = {"4.1", "4.2"}
        keys = ["5.1", "4.3", "2.1"]
        fog = {2: frozenset(), 4: frozenset(), 5: cells(TASKS["5.1"]["plan"][0])}
        ready, skipped = available_tasks(keys, done, fog)
        self.assertEqual(ready, ["2.1"])
        self.assertIn("探索", skipped["5.1"])
        self.assertIn("前置", skipped["4.3"])
        self.assertEqual(done, {"4.1", "4.2"})
        self.assertEqual(next_mastery(done, fog), "2.1")
        self.assertTrue(exploration_issue("2.1", {}))
        self.assertFalse(exploration_issue("2.1", None))
        self.assertEqual(
            available_tasks(
                list(route()), set(), dict.fromkeys(range(42), frozenset())
            ),
            (list(route()), {}),
        )

    def test_partial_board_still_requires_enough_confirmed_cells(self):
        center = (640, 360)
        points = [(x, y, hue) for x, y, hue in BOARDS[18]["map"] if hue]
        palette = {
            "r": "red",
            "g": "green",
            "b": "#2480ff",
            "y": "yellow",
            "p": "#b328ff",
        }
        im = Image.new("RGB", (1280, 720))
        im.paste("white", (260, 14, 309, 42))
        for x, y, hue in points[12:]:
            a, b = project(x, y)
            im.paste(palette[hue], (a - 6, b - 6, a + 7, b + 7))
        mask = {(x, y) for x, y, hue in points[:12]}
        self.assertLess(board_score(im, 18, center), 0.75)
        check_board(im, 18, center, mask)
        with self.assertRaises(ValueError):
            check_board(im, 18, center, {(x, y) for x, y, hue in points[:-8]})
        self.assertLess(board_score(Image.new("RGB", im.size), 18, center, mask), 0.75)

    def test_new_skill_reactivates_deferred_tasks_in_order(self):
        done = {"4.1", "4.2", "9.1"}
        fog = dict.fromkeys([4, 5, 9, 18], frozenset())
        ready, skipped = available_tasks(
            ["9.3", "5.1", "4.3", "9.2", "18.1", "18.1"], done, fog
        )
        self.assertEqual(ready, ["18.1", "4.3", "9.2", "5.1", "9.3"])
        self.assertEqual(skipped, {})
        self.assertEqual(done, {"4.1", "4.2", "9.1"})

    def test_only_infusion_for_the_correct_role_releases_colours(self):
        fog = dict.fromkeys([10, 13], frozenset())
        keys = ["13.1", "10.1"]
        self.assertEqual(available_tasks(keys, {"7.1"}, fog), (["10.1", "13.1"], {}))
        ready, skipped = available_tasks(["13.1"], {"7.1"}, fog)
        self.assertFalse(ready)
        self.assertIn("灌输", skipped["13.1"])

    def test_blue_route_only_needs_open_blue_regions(self):
        points = [(q, r, hue) for q, r, hue in BOARDS[5]["map"] if hue]
        hidden = frozenset((x, y) for x, y, hue in points if hue != "b")
        self.assertEqual(len(hidden), 12)
        self.assertEqual(exploration_issue("5.1", {5: hidden}), "")
        self.assertEqual({m[0][0] for m in TASKS["5.1"]["plan"]}, {"b"})
        self.assertIn("探索", exploration_issue("5.1", {5: hidden | {(-2, 4)}}))
        self.assertEqual(evaluate(5, TASKS["5.1"]["plan"])[0]["def"], 3700)
