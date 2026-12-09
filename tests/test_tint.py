from clitint import formatter, strip_colours, escapes, one_decision, colours_on, TrueColourWarning
from typing import Any
import clitint
import clitint._tint as tint
import subprocess
import sys
import os
import pytest
import warnings


@pytest.fixture(autouse = True)
def colours_wanted(monkeypatch):
    """
    Most tests are about what a spec is turned into, so they need colours on: whatever the shell
    exports, and although pytest's captured output is no terminal.
    """
    for name in ("CLITINT_COLOURS_OFF", "NO_COLOR", "ANSI_COLORS_DISABLED"):
        monkeypatch.delenv(name, raising = False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setattr(tint, "_CHOSEN", None)
    monkeypatch.setattr(tint, "_decided", None)
    #* A colour a test creates is gone after it, and the 24-bit answer and its warning are asked afresh.
    colours, backgrounds = dict(tint._COLOURS), dict(tint._BACKGROUNDS)
    monkeypatch.setattr(tint, "_RGB_ESCAPES", {})
    monkeypatch.setattr(tint, "_SHOWS_RGB", None)
    monkeypatch.setattr(tint, "_warned", False)
    yield
    tint._COLOURS.clear(); tint._COLOURS.update(colours)
    tint._BACKGROUNDS.clear(); tint._BACKGROUNDS.update(backgrounds)


#* The escape sequences, written out here a second time: what a terminal is to be sent.
RGB = {"orange": "255;165;0", "pink": "255;192;203", "purple": "128;0;128", "brown": "165;42;42", "teal": "0;128;128", "gold": "255;215;0", "maroon": "128;0;0", "navy": "0;0;128", "olive": "128;128;0", "coral": "255;127;80", "lime": "0;255;0"}
CODES = {"bold": "\x1b[1m", "dim": "\x1b[2m", "italic": "\x1b[3m", "underline": "\x1b[4m",
         "black": "\x1b[30m", "red": "\x1b[31m", "green": "\x1b[32m", "yellow": "\x1b[33m", "blue": "\x1b[34m",
         "magenta": "\x1b[35m", "cyan": "\x1b[36m", "white": "\x1b[37m", "grey": "\x1b[90m",
         **{name: f"\x1b[38;2;{rgb}m" for name, rgb in RGB.items()}}
BACK = {"black": "\x1b[40m", "red": "\x1b[41m", "green": "\x1b[42m", "yellow": "\x1b[43m", "blue": "\x1b[44m",
        "magenta": "\x1b[45m", "cyan": "\x1b[46m", "white": "\x1b[47m", "grey": "\x1b[100m",
        **{name: f"\x1b[48;2;{rgb}m" for name, rgb in RGB.items()}}
COLOURS = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white", "grey", *RGB]
ATTRS = ["bold", "dim", "italic", "underline"]


def styled(text: str, color: Any = None, attrs: Any = (), on: Any = None) -> str:
    """``text`` as ``formatter`` has to return it: attributes, colour, background, and a reset behind."""
    return ("".join(CODES[attr] for attr in attrs) + (CODES[color] if color else "") + (BACK[on] if on else "")
            + text + "\x1b[0m")


# ═════════════════════════════════════════════════════════════════════════════
#  WHAT A SPEC IS TURNED INTO
# ═════════════════════════════════════════════════════════════════════════════

class TestFormatter:

    def test_returns_the_text_between_the_sequences(self):
        assert formatter("hello", "red") == "\x1b[31mhello\x1b[0m"
        assert formatter("hello", "bold_red") == "\x1b[1m\x1b[31mhello\x1b[0m"
        assert formatter("hello", "bold") == "\x1b[1mhello\x1b[0m"

    def test_the_tables_are_the_sequences_written_here(self):
        assert clitint.ATTRIBUTES | clitint.COLOURS == CODES
        assert clitint.BACKGROUNDS == BACK

    @pytest.mark.parametrize("color", COLOURS)
    def test_each_colour_alone_with_each_attribute_and_as_a_background(self, color):
        assert formatter("text", color) == styled("text", color)
        for attr in ATTRS:
            assert formatter("text", f"{attr}_{color}") == styled("text", color, [attr])
        assert formatter("text", f"highlight_{color}") == styled("text", on = color)
        assert formatter("text", f"bold_white_highlight_{color}") == styled("text", "white", ["bold"], color)

    @pytest.mark.parametrize("color", COLOURS)
    def test_the_order_in_a_spec_does_not_matter(self, color):
        expected = styled("t", color, ["bold", "underline"], "blue")
        for spec in (f"bold_underline_{color}_highlight_blue", f"highlight_blue_{color}_underline_bold", f"underline_highlight_blue_bold_{color}"):
            assert formatter("t", spec) == expected

    def test_a_style_named_twice_is_written_once(self):
        assert formatter("t", "bold_red_bold_red") == styled("t", "red", ["bold"])

    # --- text variants ---

    def test_empty_text(self):
        assert formatter("", "red") == styled("", "red")

    def test_text_with_special_characters(self):
        assert formatter("hi\nthere", "red") == styled("hi\nthere", "red")

    @pytest.mark.parametrize("text", [5, 2.5, None, ("a", 1), ["x"], b"raw", ValueError("no")], ids = repr)
    def test_text_that_is_no_string(self, text):
        assert formatter(text, "bold_red") == styled(str(text), "red", ["bold"])

    @pytest.mark.parametrize("text", ["\x1b[31mred\x1b[0m", "%d %s", "{0}", "\x00x\x00", "a\x00b"])
    def test_text_is_never_read_as_anything_else(self, text):
        assert formatter(text, "bold_green") == styled(text, "green", ["bold"])

    # --- what there is no style for ---

    @pytest.mark.parametrize("spec", ["violet", "", "bold_violet", "highlight", "highlight_bold", "light_red", "turquoise", "red_highlight", "on_blue"])
    def test_an_unknown_style_is_refused_by_name(self, spec):
        for _ in range(2):                                          # the refusal is not remembered as an answer
            with pytest.raises(ValueError, match = "unknown style"):
                formatter("text", spec)

    @pytest.mark.parametrize("spec, why", [("red_blue", "two colours"), ("highlight_red_highlight_blue", "two backgrounds")])
    def test_two_colours_or_two_backgrounds_are_refused(self, spec, why):
        with pytest.raises(ValueError, match = why):
            formatter("text", spec)

    def test_with_colours_off_the_spec_is_not_read(self, monkeypatch):
        monkeypatch.setenv("CLITINT_COLOURS_OFF", "1")
        assert formatter("text", "bold_red") == "text" and formatter(5, "violet") == "5"


def test_the_sequences_are_the_ones_termcolor_writes():
    #* Where termcolor happens to be installed: text is, to the byte, what it makes.
    termcolor = pytest.importorskip("termcolor")
    for color in COLOURS:
        name: Any = tuple(map(int, RGB[color].split(";"))) if color in RGB else ("light_grey" if color == "white" else color)
        if color in ("grey", "white"):
            continue                                                # termcolor's names for 90 / 37 changed across versions
        assert formatter("x", color) == termcolor.colored("x", name, force_color = True)
        assert formatter("x", f"bold_{color}") == termcolor.colored("x", name, attrs = ["bold"], force_color = True)
    assert formatter("x", "bold") == termcolor.colored("x", attrs = ["bold"], force_color = True)


def test_the_package_imports_nothing_but_the_standard_library():
    code = ("import sys; before = set(sys.modules); import clitint\n"
            "new = {name.split('.')[0] for name in set(sys.modules) - before}\n"
            "print(sorted(new - set(sys.stdlib_module_names) - {'clitint'}))")
    done = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True)
    assert done.stdout.strip() == "[]", done.stdout + done.stderr


def test_a_spec_is_worked_out_once_not_once_per_text(monkeypatch):
    asked = []
    real = tint._escapes
    monkeypatch.setattr(tint, "_escapes", lambda spec: asked.append(spec) or real(spec))
    monkeypatch.setattr(tint, "_ESCAPES", {})
    texts = [formatter(word, "bold_yellow") for word in ("int", "str", "float")] + [formatter("x", "bold_red")]
    assert texts == [styled(w, "yellow", ["bold"]) for w in ("int", "str", "float")] + [styled("x", "red", ["bold"])]
    assert asked == ["bold_yellow", "bold_red"]


# ═════════════════════════════════════════════════════════════════════════════
#  STRIPPING, ESCAPES, ONE DECISION
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("spec", ["red", "bold_orange", "underline_white_highlight_grey", "highlight_orange"])
def test_strip_colours_gives_the_text_back(spec):
    assert strip_colours(formatter("a b\nc", spec)) == "a b\nc"
    assert strip_colours("plain") == "plain"
    assert strip_colours(formatter("x", "red") + " and " + formatter("y", "bold")) == "x and y"


def test_escapes_are_the_formatter_s_sequences_whatever_colours_say(monkeypatch):
    before, after, bold_before, bold_after = escapes("red", "bold")
    assert f"{before}x{after}" == formatter("x", "red") and f"{bold_before}x{bold_after}" == formatter("x", "bold")
    monkeypatch.setenv("CLITINT_COLOURS_OFF", "1")
    assert escapes("red") == ("\x1b[31m", "\x1b[0m")
    with pytest.raises(ValueError):
        escapes("violet")


def test_one_decision_asks_once_and_leaves_nothing_behind(monkeypatch):
    asked = []
    real = tint._colours_now
    monkeypatch.setattr(tint, "_colours_now", lambda: asked.append(1) or real())
    with one_decision():
        words = [formatter(w, "bold") for w in "abcde"]
        assert colours_on()                                         # the answer kept: not asked again
    assert len(asked) == 1 and all("\x1b[" in w for w in words)
    assert tint._decided is None
    monkeypatch.setenv("CLITINT_COLOURS_OFF", "1")
    with one_decision():
        assert formatter("x", "bold") == "x" and not colours_on()


# ═════════════════════════════════════════════════════════════════════════════
#  WHEN TEXT IS COLOURED
# ═════════════════════════════════════════════════════════════════════════════

class _Stream:
    def __init__(self, terminal: bool) -> None:
        self.terminal = terminal

    def isatty(self) -> bool:
        return self.terminal

    def write(self, text: str) -> int:
        return len(text)

    def flush(self) -> None:
        pass


def _streams(monkeypatch, out: bool, err: bool) -> None:
    monkeypatch.delenv("FORCE_COLOR", raising = False)
    monkeypatch.delenv("TERM", raising = False)
    monkeypatch.setattr(sys, "stdout", _Stream(out))
    monkeypatch.setattr(sys, "stderr", _Stream(err))
    #* Windows: the console is asked once whether it shows escape sequences, and a CI runner has none. These tests
    #* are about the streams, so the console says yes (the Windows tests below set it as they need).
    monkeypatch.setattr(tint, "_CONSOLE_SHOWS_ESCAPES", True)


@pytest.mark.parametrize("out, err, expected", [
    (True, True, True),             # a terminal: someone is reading
    (True, False, False),           # 2> errors.log
    (False, True, False),           # | less, > out.txt
    (False, False, False),          # a CI job, a service
    ])
def test_colours_need_both_streams_to_be_terminals(monkeypatch, out, err, expected):
    _streams(monkeypatch, out, err)
    assert clitint.colours_on() is expected
    assert (formatter("x", "bold") != "x") is expected


def test_the_environment_decides_before_the_streams(monkeypatch):
    _streams(monkeypatch, True, True)
    for name, value in (("CLITINT_COLOURS_OFF", "1"), ("NO_COLOR", "1"), ("ANSI_COLORS_DISABLED", "1"), ("TERM", "dumb")):
        monkeypatch.setenv(name, value)
        assert clitint.colours_on() is False, name
        monkeypatch.delenv(name)
    _streams(monkeypatch, False, False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert clitint.colours_on() is True
    monkeypatch.setenv("CLITINT_COLOURS_OFF", "1")           # off wins over forced
    assert clitint.colours_on() is False


def test_the_program_decides_before_the_environment(monkeypatch):
    _streams(monkeypatch, False, False)
    clitint.turn_colours_on()
    assert clitint.colours_on() and formatter("x", "red") == styled("x", "red")
    monkeypatch.setenv("FORCE_COLOR", "1")
    clitint.turn_colours_off()
    assert not clitint.colours_on() and formatter("x", "red") == "x"
    clitint.let_the_environment_decide()
    assert clitint.colours_on()                                # FORCE_COLOR again


def test_a_stream_without_isatty_is_no_terminal(monkeypatch):
    monkeypatch.delenv("FORCE_COLOR", raising = False)
    monkeypatch.setattr(sys, "stdout", None)                    # pythonw, a detached process
    monkeypatch.setattr(sys, "stderr", object())
    assert clitint.colours_on() is False and formatter("x", "red") == "x"


def test_the_environment_is_read_as_it_is_now(monkeypatch):
    #* colours_on reads the dictionary below os.environ. That is the same data, whichever way it is
    #* changed, and another mapping put in the place of os.environ is read as well.
    for name in ("CLITINT_COLOURS_OFF", "NO_COLOR", "ANSI_COLORS_DISABLED", "FORCE_COLOR", "TERM"):
        monkeypatch.delenv(name, raising = False)
    monkeypatch.setattr(tint, "_are_streams_terminals", lambda: True)
    assert tint._ENV is os.environ and tint.colours_on()
    steps = [("TERM", "dumb", False), ("FORCE_COLOR", "1", True), ("ANSI_COLORS_DISABLED", "", False)]
    for name, value, expected in steps:
        os.environ[name] = value
        assert tint.colours_on() is expected
    for name, _, _ in steps:
        del os.environ[name]
    assert tint.colours_on()
    os.environ.update({"CLITINT_COLOURS_OFF": "1"})
    assert not tint.colours_on()
    os.environ.pop("CLITINT_COLOURS_OFF")
    monkeypatch.setattr(os, "environ", {"NO_COLOR": "1"})           # a plain dictionary in its place
    assert not tint.colours_on()
    monkeypatch.setattr(os, "environ", {"TERM": "xterm"})
    assert tint.colours_on()
    monkeypatch.setattr(tint, "_ENV", None)                         # a Python without that dictionary: the same answers
    assert tint.colours_on()
    monkeypatch.setattr(os, "environ", {"TERM": "dumb"})
    assert not tint.colours_on()


def test_a_child_process_is_plain_when_piped_and_coloured_when_forced():
    code = "from clitint import formatter; print(repr(formatter('x', 'red')))"
    env = {k: v for k, v in os.environ.items() if k not in ("FORCE_COLOR", "NO_COLOR", "CLITINT_COLOURS_OFF")}
    piped = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True, env = env)
    forced = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True, env = env | {"FORCE_COLOR": "1"})
    assert piped.stdout.strip() == "'x'"
    assert forced.stdout.strip() == repr(styled("x", "red"))


# ═════════════════════════════════════════════════════════════════════════════
#  WHAT A LIBRARY BUILT ON CLITINT USES
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("fast", [True, False])
def test_an_off_switch_of_a_library_s_own(monkeypatch, fast):
    monkeypatch.setattr(tint, "_OFF", tint._OFF)
    monkeypatch.setattr(tint, "_K_MORE", tint._K_MORE)
    monkeypatch.setattr(tint, "_ENV", tint._ENV if fast else None)
    clitint.add_off_switch("MYLIB_COLOURS_OFF")
    clitint.add_off_switch("MYLIB_COLOURS_OFF")                    # twice is once
    assert tint._OFF == ("CLITINT_COLOURS_OFF", "MYLIB_COLOURS_OFF")
    assert clitint.colours_on()                                    # FORCE_COLOR, from the fixture
    for value, on in (("0", True), ("", True), ("yes", True), ("1", False)):
        monkeypatch.setenv("MYLIB_COLOURS_OFF", value)
        assert clitint.colours_on() is on, value                   # "1" and nothing else
    monkeypatch.setenv("CLITINT_COLOURS_OFF", "1")
    monkeypatch.delenv("MYLIB_COLOURS_OFF")
    assert not clitint.colours_on()                                # clitint's own still counts


@pytest.mark.parametrize("name", ["", None, 5])
def test_an_off_switch_is_a_name(name):
    with pytest.raises(TypeError):
        clitint.add_off_switch(name)


def test_create_colour_adds_a_name_for_specs_and_backgrounds(monkeypatch):
    assert clitint.create_colour("steel", 70, 130, 180) == "steel"
    assert formatter("x", "steel") == "\x1b[38;2;70;130;180mx\x1b[0m"
    assert formatter("x", "bold_steel") == "\x1b[1m\x1b[38;2;70;130;180mx\x1b[0m"
    assert formatter("x", "white_highlight_steel") == "\x1b[37m\x1b[48;2;70;130;180mx\x1b[0m"
    assert escapes("steel") == ("\x1b[38;2;70;130;180m", "\x1b[0m")
    with pytest.raises(ValueError, match = "two colours"):
        formatter("x", "red_steel")
    assert clitint.create_colour("ink", 0, 0, 0) == "ink" and formatter("x", "ink") == "\x1b[38;2;0;0;0mx\x1b[0m"


@pytest.mark.parametrize("name, why", [
    ("", "without '_'"), ("steel_blue", "without '_'"), ("red", "already a style"), ("bold", "already a style"),
    ("highlight", "already a style"), ("orange", "another colour"),
    ])
def test_create_colour_refuses_a_bad_name(name, why, monkeypatch):
    with pytest.raises(ValueError, match = why):
        clitint.create_colour(name, 1, 2, 3)
    assert name not in tint.COLOURS or name in CODES                  # nothing was added


@pytest.mark.parametrize("rgb", [(256, 0, 0), (0, -1, 0), (0, 0, 999)])
def test_create_colour_refuses_a_component_out_of_range(rgb, monkeypatch):
    with pytest.raises(ValueError, match = "0 to 255"):
        clitint.create_colour("steel", *rgb)
    assert "steel" not in tint.COLOURS


@pytest.mark.parametrize("bad", [(None, 1, 2, 3), (5, 1, 2, 3), ("steel", 1.0, 2, 3), ("steel", 1, "2", 3), ("steel", True, 2, 3)])
def test_create_colour_refuses_a_wrong_type(bad, monkeypatch):
    with pytest.raises(TypeError):
        clitint.create_colour(*bad)
    assert "steel" not in tint.COLOURS


def test_create_multiple_colours_adds_each_and_returns_the_names_in_order(monkeypatch):
    assert clitint.create_multiple_colours({"steel": (70, 130, 180), "sand": (194, 178, 128)}) == ("steel", "sand")
    assert formatter("x", "steel_highlight_sand") == "\x1b[38;2;70;130;180m\x1b[48;2;194;178;128mx\x1b[0m"
    assert clitint.create_multiple_colours({}) == ()


@pytest.mark.parametrize("third", [
    ("red", (1, 2, 3)), ("ink_blue", (1, 2, 3)), ("ink", (1, 2, 300)), ("ink", (1, 2)), ("ink", [1, 2, 3]),
    ("ink", (1, 2, "3")),
    ])
def test_create_multiple_colours_is_all_or_none(third, monkeypatch):
    colours_before, backgrounds_before = dict(tint.COLOURS), dict(tint.BACKGROUNDS)
    with pytest.raises((TypeError, ValueError)):
        clitint.create_multiple_colours({"steel": (70, 130, 180), "sand": (194, 178, 128), third[0]: third[1]})
    assert tint.COLOURS == colours_before and tint.BACKGROUNDS == backgrounds_before
    assert clitint.create_multiple_colours({"steel": (70, 130, 180)}) == ("steel",)    # the names are free again


def test_create_colour_matches_termcolor_s_rgb():
    termcolor = pytest.importorskip("termcolor")
    name = clitint.create_colour("sand", 194, 178, 128)
    assert formatter("x", name) == termcolor.colored("x", (194, 178, 128), force_color = True)


def test_the_tables_are_read_only():
    for table in (clitint.ATTRIBUTES, clitint.COLOURS, clitint.BACKGROUNDS):
        with pytest.raises(TypeError):
            table["steel"] = "\x1b[1m"                                    # type: ignore[index]
    clitint.create_colour("steel", 70, 130, 180)
    assert clitint.COLOURS["steel"] == "\x1b[38;2;70;130;180m"             # a view: what is created shows


def test_create_colour_twice_with_the_same_components_is_once():
    assert clitint.create_colour("steel", 70, 130, 180) == clitint.create_colour("steel", 70, 130, 180) == "steel"
    assert clitint.create_colour("teal", 0, 128, 128) == "teal"           # a built-in one, the same: fine too
    assert formatter("x", "steel") == "\x1b[38;2;70;130;180mx\x1b[0m"
    with pytest.raises(ValueError, match = "another colour"):
        clitint.create_colour("steel", 70, 130, 181)
    assert formatter("x", "steel") == "\x1b[38;2;70;130;180mx\x1b[0m"     # not changed


def test_create_multiple_colours_keeps_a_colour_that_was_there_when_it_fails():
    with pytest.raises(ValueError):
        clitint.create_multiple_colours({"teal": (0, 128, 128), "steel": (70, 130, 180), "ink": (1, 2, 300)})
    assert "teal" in clitint.COLOURS and "steel" not in clitint.COLOURS
    assert clitint.create_multiple_colours({"teal": (0, 128, 128), "steel": (70, 130, 180)}) == ("teal", "steel")


def test_colours_on_gives_the_answer_kept_and_decide_asks_again(monkeypatch):
    with one_decision() as on:
        monkeypatch.setenv("CLITINT_COLOURS_OFF", "1")
        assert on is True and colours_on() is True
    assert colours_on() is False
    monkeypatch.delenv("CLITINT_COLOURS_OFF")
    assert clitint.decide() is True
    monkeypatch.setenv("CLITINT_COLOURS_OFF", "1")
    assert colours_on() is True and clitint.decide() is False and colours_on() is False
    clitint.release()


def test_coloured_is_gone():
    assert not hasattr(clitint, "coloured") and "coloured" not in clitint.__all__


# ═════════════════════════════════════════════════════════════════════════════
#  24-BIT COLOUR WHERE THE TERMINAL MAY NOT SHOW IT
# ═════════════════════════════════════════════════════════════════════════════

TRUE_COLOUR_NAMES = ("COLORTERM", "WT_SESSION", "TERM_PROGRAM", "TERM")


@pytest.fixture
def on_a_plain_terminal(monkeypatch):
    """Colours on because both streams are terminals (not forced), on a terminal that says nothing of 24-bit."""
    monkeypatch.delenv("FORCE_COLOR")
    for name in TRUE_COLOUR_NAMES:
        monkeypatch.delenv(name, raising = False)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setattr(tint, "_are_streams_terminals", lambda: True)
    assert colours_on()


def test_24_bit_text_is_plain_with_one_warning_where_the_terminal_may_not_show_it(on_a_plain_terminal):
    with pytest.warns(TrueColourWarning, match = "24-bit") as caught:
        assert formatter("x", "bold_teal") == "x"                          # no formatting at all
    assert caught[0].filename == __file__                                  # points at the caller
    with warnings.catch_warnings():
        warnings.simplefilter("error")                                     # once per process: no second one
        assert formatter("x", "orange") == "x"
        assert formatter("x", f"{clitint.create_colour('steel', 70, 130, 180)}") == "x"
        assert formatter("x", "red_highlight_blue") == "\x1b[31m\x1b[44mx\x1b[0m"   # the basic colours: as ever
    assert escapes("teal") == ("\x1b[38;2;0;128;128m", "\x1b[0m")           # the raw sequences, as asked


@pytest.mark.parametrize("name, value", [
    ("COLORTERM", "truecolor"), ("COLORTERM", "24bit"), ("COLORTERM", "TrueColor"), ("WT_SESSION", "1d3b"),
    ("TERM_PROGRAM", "iTerm.app"), ("TERM_PROGRAM", "vscode"), ("TERM_PROGRAM", "WezTerm"),
    ("TERM", "xterm-kitty"), ("TERM", "alacritty"), ("TERM", "xterm-direct"), ("TERM", "foot"),
    ])
def test_24_bit_text_is_written_where_the_terminal_says_it_shows_it(name, value, on_a_plain_terminal, monkeypatch):
    monkeypatch.setenv(name, value)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert formatter("x", "teal") == "\x1b[38;2;0;128;128mx\x1b[0m"


@pytest.mark.parametrize("name, value", [
    ("COLORTERM", ""), ("COLORTERM", "yes"), ("TERM_PROGRAM", "Apple_Terminal"), ("TERM", "xterm-256color"),
    ("TERM", "screen"),
    ])
def test_a_terminal_that_says_nothing_of_24_bit_is_taken_not_to_show_it(name, value, on_a_plain_terminal, monkeypatch):
    monkeypatch.setenv(name, value)
    assert tint._terminal_shows_rgb() is False


def test_a_windows_console_that_took_the_sequences_shows_24_bit(on_a_plain_terminal, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(tint, "_CONSOLE_SHOWS_ESCAPES", True)
    assert tint._terminal_shows_rgb() is True
    monkeypatch.setattr(tint, "_CONSOLE_SHOWS_ESCAPES", False)
    assert tint._terminal_shows_rgb() is False


@pytest.mark.parametrize("force", ["FORCE_COLOR", "turn_colours_on"])
def test_forced_colours_write_24_bit_without_asking(force, on_a_plain_terminal, monkeypatch):
    if force == "FORCE_COLOR":
        monkeypatch.setenv("FORCE_COLOR", "1")
    else:
        clitint.turn_colours_on()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert formatter("x", "teal") == "\x1b[38;2;0;128;128mx\x1b[0m"
    assert tint._SHOWS_RGB is None                                         # the terminal was not even asked


def test_24_bit_follows_the_answer_kept_by_one_decision(on_a_plain_terminal, monkeypatch):
    monkeypatch.setenv("COLORTERM", "truecolor")
    with one_decision():
        assert formatter("x", "teal") == "\x1b[38;2;0;128;128mx\x1b[0m"
    monkeypatch.setenv("NO_COLOR", "1")
    assert formatter("x", "teal") == "x"


def test_decide_keeps_the_answer_until_release(monkeypatch):
    assert clitint.decision() is None
    assert clitint.decide() is True
    monkeypatch.setenv("CLITINT_COLOURS_OFF", "1")
    assert clitint.decision() is True and colours_on() and formatter("x", "red") == styled("x", "red")
    clitint.release()
    assert clitint.decision() is None and formatter("x", "red") == "x"


def test_one_decision_inside_another_keeps_the_outer_answer(monkeypatch):
    with one_decision() as outer:
        monkeypatch.setenv("CLITINT_COLOURS_OFF", "1")
        with one_decision() as inner:
            assert outer is inner is True
        assert clitint.decision() is True                          # the inner one left it in place
    assert clitint.decision() is None


# ═════════════════════════════════════════════════════════════════════════════
#  THE STANDARDS: AN EMPTY VALUE IS NO VALUE
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("fast", [True, False])
def test_an_empty_no_color_or_force_color_says_nothing(monkeypatch, fast):
    #* no-color.org and force-color.org: "present and not an empty string". FORCE_COLOR=0 forces too.
    monkeypatch.setattr(tint, "_ENV", tint._ENV if fast else None)
    _streams(monkeypatch, False, False)
    monkeypatch.setenv("NO_COLOR", "")
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert colours_now() is True                           # an empty NO_COLOR doesn't switch off
    monkeypatch.setenv("NO_COLOR", "0")
    assert colours_now() is False                          # any other value does, "0" included
    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setenv("FORCE_COLOR", "")
    assert colours_now() is False                          # an empty FORCE_COLOR forces nothing: the streams decide
    _streams(monkeypatch, True, True)
    monkeypatch.setenv("FORCE_COLOR", "")
    assert colours_now() is True
    _streams(monkeypatch, False, False)
    for value in ("0", "1", "3", "false"):
        monkeypatch.setenv("FORCE_COLOR", value)
        assert colours_now() is True, value


def colours_now() -> bool:
    return clitint.colours_on()


# ═════════════════════════════════════════════════════════════════════════════
#  WINDOWS: THE CONSOLE IS ASKED TO READ ESCAPE SEQUENCES
# ═════════════════════════════════════════════════════════════════════════════

class _Kernel32:
    """A stand-in for ``ctypes.windll.kernel32``: a console per handle, its mode, and whether it takes a new one."""

    def __init__(self, modes: dict[int, int | None], refuses: bool = False) -> None:
        self.modes, self.refuses, self.set = modes, refuses, []

    def GetStdHandle(self, which: int) -> int:
        return 100 - which                                      # 111 for stdout, 112 for stderr

    def GetConsoleMode(self, handle: int, mode: Any) -> bool:
        value = self.modes.get(100 - handle)
        if value is None:
            return False                                        # no console: a file or a pipe
        import ctypes
        ctypes.cast(mode, ctypes.POINTER(ctypes.c_uint32)).contents.value = value
        return True

    def SetConsoleMode(self, handle: int, mode: int) -> bool:
        self.set.append((100 - handle, mode))
        return not self.refuses


def test_the_windows_console_is_switched_to_read_sequences():
    kernel = _Kernel32({-11: 0x3, -12: 0x3})
    assert tint._win32_sequences_compat_api(kernel) is True
    assert kernel.set == [(-11, 0x7), (-12, 0x7)]               # the mode as it was, and virtual terminal on


def test_a_console_that_reads_them_already_is_left_alone():
    kernel = _Kernel32({-11: 0x7, -12: None})                   # stderr is no console
    assert tint._win32_sequences_compat_api(kernel) is True and kernel.set == []


def test_a_console_that_refuses_or_no_console_at_all_means_plain_text(monkeypatch):
    assert tint._win32_sequences_compat_api(_Kernel32({-11: 0x3, -12: 0x3}, refuses = True)) is False
    assert tint._win32_sequences_compat_api(_Kernel32({-11: None, -12: None})) is False
    _streams(monkeypatch, True, True)
    monkeypatch.setattr(tint, "_CONSOLE_SHOWS_ESCAPES", False)                # such a console, found earlier
    monkeypatch.setattr(tint, "_std_streams", (None, None, False))
    assert clitint.colours_on() is False                        # terminals, but the sequences would show as text
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert clitint.colours_on() is True                         # forced: the reader knows best


def test_elsewhere_the_console_is_never_asked():
    assert sys.platform == "win32" or (tint._CONSOLE_SHOWS_ESCAPES is True and tint._enable_windows_sequences() is True)


def test_importing_loads_neither_typing_nor_re():
    #* They were 3.4 ms of a 4.1 ms start (2026-11-15): annotations are text, re comes with strip_colours.
    #* What importing clitint adds, not what is loaded: on Windows the interpreter's own start loads `re`.
    code = ("import sys; before = set(sys.modules); import clitint\n"
            "print(sorted(m for m in ('typing', 're') if m in sys.modules and m not in before))")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output = True, text = True)
    assert done.stdout.strip() == "[]", done.stdout + done.stderr
