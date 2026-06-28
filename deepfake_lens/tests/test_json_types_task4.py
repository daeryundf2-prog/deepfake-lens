from __future__ import annotations

import unittest

from deepfake_lens.json_types import (
    float_value,
    int_value,
    object_items,
    object_list,
    object_rows,
    object_value,
    string_list,
)


class JsonTypesTask4Tests(unittest.TestCase):
    def test_object_value_returns_copy_when_payload_is_mapping(self) -> None:
        source = {"score": 87, "nested": {"level": "L2"}}

        payload = object_value(source)

        self.assertEqual(payload["score"], 87)
        self.assertIsNot(payload, source)

    def test_object_value_rejects_list_scalar_and_none(self) -> None:
        for value in ([("score", 87)], 87, "{}", None):
            with self.subTest(value=value):
                self.assertEqual(object_value(value), {})

    def test_object_rows_filters_non_mapping_rows(self) -> None:
        rows = object_rows([{"score": 91}, 42, ["bad"], {"score": "17"}])

        self.assertEqual(rows, [{"score": 91}, {"score": "17"}])

    def test_scalar_helpers_parse_numbers_without_attribute_errors(self) -> None:
        self.assertEqual(int_value("37.9"), 37)
        self.assertEqual(int_value({"score": 37}, default=5), 5)
        self.assertEqual(float_value("0.75"), 0.75)
        self.assertEqual(float_value(["bad"], default=0.25), 0.25)

    def test_list_and_items_helpers_narrow_safely(self) -> None:
        self.assertEqual(object_list({"not": "a list"}), [])
        self.assertEqual(object_list([1, {"a": 2}]), [1, {"a": 2}])
        self.assertEqual(string_list(["a", 2, "b"]), ["a", "b"])
        self.assertEqual(object_items({"a": 1, 2: "b"}), (("a", 1), ("2", "b")))


if __name__ == "__main__":
    unittest.main()
