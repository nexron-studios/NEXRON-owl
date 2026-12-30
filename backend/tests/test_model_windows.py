from __future__ import annotations

import unittest

from app.providers.claude_api import model_windows

RESET = "2027-01-03T04:00:00+00:00"


def _scoped(scope: object, percent: object = 92) -> dict[str, object]:
    return {
        "kind": "weekly_scoped",
        "percent": percent,
        "resets_at": RESET,
        "scope": scope,
    }


class ModelWindowTests(unittest.TestCase):
    def test_the_fable_limit_becomes_a_window(self) -> None:
        limits = [
            {"kind": "weekly_all", "percent": 54, "resets_at": RESET, "scope": None},
            _scoped({"model": {"id": None, "display_name": "Fable"}, "surface": None}),
        ]

        (window,) = model_windows(limits)

        self.assertEqual(window.key, "weekly_scoped:fable")
        self.assertEqual(window.label, "Fable")
        self.assertEqual(window.remaining_percent, 8)
        self.assertEqual(window.window_minutes, 10080)
        self.assertIsNotNone(window.resets_at)
        self.assertFalse(window.primary)

    def test_a_changed_shape_yields_no_window_instead_of_an_error(self) -> None:
        fable = {"model": {"display_name": "Fable"}}
        for limits in (
            None,
            {},
            ["text"],
            [_scoped(None)],
            [_scoped({"model": None})],
            [_scoped({"model": {"display_name": None}})],
            [_scoped(fable, percent=None)],
        ):
            with self.subTest(limits=limits):
                self.assertEqual(model_windows(limits), [])


if __name__ == "__main__":
    unittest.main()
