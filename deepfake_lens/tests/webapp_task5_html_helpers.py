from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser


@dataclass(frozen=True, slots=True)
class Button:
    text: str
    attrs: dict[str, str]
    form_id: str | None


class _ButtonParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.buttons: list[Button] = []
        self._form_id: str | None = None
        self._button_attrs: dict[str, str] | None = None
        self._button_form_id: str | None = None
        self._button_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {key: value or "" for key, value in attrs}
        if tag == "form":
            self._form_id = attr_map.get("id")
        if tag == "button":
            self._button_attrs = attr_map
            self._button_form_id = self._form_id
            self._button_text = []

    def handle_data(self, data: str) -> None:
        if self._button_attrs is not None:
            self._button_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "button" and self._button_attrs is not None:
            text = "".join(self._button_text).strip()
            self.buttons.append(
                Button(
                    text=text, attrs=self._button_attrs, form_id=self._button_form_id
                )
            )
            self._button_attrs = None
            self._button_form_id = None
            self._button_text = []
        if tag == "form":
            self._form_id = None


def buttons(html: str) -> list[Button]:
    parser = _ButtonParser()
    parser.feed(html)
    return parser.buttons


def button_by_text(parsed_buttons: list[Button], text: str) -> Button:
    for button in parsed_buttons:
        if button.text == text:
            return button
    raise AssertionError(f"button not found: {text}")


def button_by_attribute(parsed_buttons: list[Button], name: str, value: str) -> Button:
    for button in parsed_buttons:
        if button.attrs.get(name) == value:
            return button
    raise AssertionError(f"button not found: {name}={value}")
