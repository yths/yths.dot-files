"""The measuring overlay's arithmetic: pixels to millimetres, and what is marked where."""

import json

from shared import size_overlay

#: eridu's panel and the monitor beside it: the same sizes on both, in different pixels.
PANEL = size_overlay.Screen("eDP-1", 4480, 0, 1920, 1080, 309, 174, (57, 5, 62, 5), (16, 15, 32, 15), 19)
WIDE = size_overlay.Screen("DP-2-6", 1920, 0, 2560, 1440, 607, 345, (38, 3, 41, 3), (11, 10, 21, 10), 13)


def test_a_bank_card_is_a_bank_card_on_every_screen() -> None:
    for screen in (PANEL, WIDE):
        card = next(rect for rect, part in size_overlay.parts(screen, 8) if part == "card")
        assert abs(screen.mm_across(card.width) - 85.6) < 0.2
        assert abs(screen.mm_down(card.height) - 53.98) < 0.2


def test_every_part_is_on_its_own_screen() -> None:
    for screen in (PANEL, WIDE):
        for rect, _ in size_overlay.parts(screen, 8):
            assert screen.x <= rect.x and rect.x + rect.width <= screen.x + screen.width
            assert screen.y <= rect.y and rect.y + rect.height <= screen.y + screen.height


def test_the_list_and_the_card_do_not_overlap() -> None:
    for screen in (PANEL, WIDE):
        rects = {part: rect for rect, part in size_overlay.parts(screen, 8)}
        assert rects["down"].x + rects["down"].width < rects["sizes"].x
        assert rects["sizes"].x + rects["sizes"].width < rects["card"].x


def test_program_text_is_one_pixel_size_and_a_different_height_on_each() -> None:
    """The one density X has for all the screens is what the list has to show up."""
    panel, wide = size_overlay.rows(PANEL, 116)[-1], size_overlay.rows(WIDE, 116)[-1]
    assert panel[1:] == ("19 px", "3.1 mm")
    assert wide[1:] == ("19 px", "4.6 mm")


def test_without_a_density_program_text_is_not_listed() -> None:
    assert not any("programs" in name for name, _, _ in size_overlay.rows(WIDE, None))


def test_marks_run_from_both_ends_and_leave_out_what_is_not_there() -> None:
    assert size_overlay.spans(100, (10, 5), (8, 4)) == [
        (0, 10, False), (10, 5, True), (88, 4, True), (92, 8, False),
    ]
    assert size_overlay.spans(100, (0, 5), (0, 0)) == [(0, 5, True)]


def test_the_density_is_read_from_the_resources() -> None:
    assert size_overlay.program_dpi("*background: #fff\nXft.dpi:\t116\n") == 116
    assert size_overlay.program_dpi("Xft.dpi: none\n") is None
    assert size_overlay.program_dpi("") is None


def test_the_command_carries_the_screens() -> None:
    *_, module, described = size_overlay.command([PANEL, WIDE])
    assert module == "shared.size_overlay"
    assert [size_overlay.Screen(**screen).name for screen in json.loads(described)] == ["eDP-1", "DP-2-6"]
