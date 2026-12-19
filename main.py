# ============================================================
# MKI PYTHON IDE PRO V7.2 - CODE FORMATTER
# Android / Pydroid 3 / Kivy
#
# V3 features:
# - Python syntax highlighting (Kivy CodeInput + Pygments, when available)
# - Line numbers (CodeInput)
# - Prefix-aware autocomplete popup
# - Offline AI chat and code generation using optional GGUF runtime
# - Multiple project files in a file manager
# - Run, syntax check, traceback-based debugger
# - Interactive input() dialog
# - pip installer and restricted terminal
# - APK build guide for Linux/Buildozer
#
# Compatibility notes:
# - Install Kivy in Pydroid 3.
# - Syntax highlighting requires Kivy CodeInput and Pygments.
# - Offline model execution requires a working llama-cpp-python build.
#   Native llama.cpp wheels are not guaranteed to work in Pydroid 3.
# - The GGUF model is downloaded separately by the user.
# ============================================================

import sys
import re
import ast
import keyword
import threading
import subprocess
import traceback
import io
from pathlib import Path
from datetime import datetime
from contextlib import redirect_stdout, redirect_stderr

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.core.window import Window
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.uix.textinput import TextInput
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.popup import Popup
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.spinner import Spinner

try:
    from kivy.uix.codeinput import CodeInput
    from kivy.extras.highlight import KivyLexer
    HIGHLIGHT_AVAILABLE = True
except Exception:
    CodeInput = TextInput
    KivyLexer = None
    HIGHLIGHT_AVAILABLE = False


class SmartIndentEditor(CodeInput):
    """Editor helpers: auto-indent, Tab spaces, quotes and brackets."""
    def insert_text(self, substring, from_undo=False):
        # Convert the Tab key into four spaces.
        if substring == "\\t":
            substring = "    "

        # Continue indentation when Enter is pressed.
        if substring in ("\\n", "\\r", "\\r\\n"):
            try:
                before_cursor = self.text[:self.cursor_index()]
                current_line = before_cursor.split("\\n")[-1].split("\\r")[-1]
                leading = current_line[:len(current_line) - len(current_line.lstrip(" \\t"))]
                extra = "    " if current_line.rstrip().endswith(":") else ""
                substring = "\\n" + leading + extra
            except Exception:
                substring = "\\n"
            return super().insert_text(substring, from_undo=from_undo)

        # Automatically add a matching quote.
        quote_pairs = {"'": "'", '"': '"'}
        if not from_undo and substring in quote_pairs:
            try:
                index = self.cursor_index()
                if index < len(self.text) and self.text[index] == substring:
                    return super().insert_text(substring, from_undo=from_undo)
                result = super().insert_text(substring, from_undo=from_undo)
                super().insert_text(substring, from_undo=True)
                self.cursor = self.get_cursor_from_index(max(0, self.cursor_index() - 1))
                return result
            except Exception:
                return super().insert_text(substring, from_undo=from_undo)

        # Automatically add matching closing brackets.
        bracket_pairs = {"(": ")", "[": "]", "{": "}"}
        if not from_undo and substring in bracket_pairs:
            result = super().insert_text(substring, from_undo=from_undo)
            try:
                index = self.cursor_index()
                closer = bracket_pairs[substring]
                if index >= len(self.text) or self.text[index] != closer:
                    super().insert_text(closer, from_undo=True)
                    self.cursor = self.get_cursor_from_index(max(0, self.cursor_index() - 1))
            except Exception:
                pass
            return result

        return super().insert_text(substring, from_undo=from_undo)

APP_NAME = "MKI PYTHON IDE PRO V8.0"
PROJECT_DIR = Path("/storage/emulated/0/MKI_Python_Projects")
MODEL_DIR = Path("/storage/emulated/0/MKI_AI_Models")
PROJECT_DIR.mkdir(parents=True, exist_ok=True)
MODEL_DIR.mkdir(parents=True, exist_ok=True)

BG = (0.045, 0.055, 0.075, 1)
PANEL = (0.095, 0.115, 0.15, 1)
EDITOR_BG = (0.025, 0.035, 0.052, 1)
BLUE = (0.16, 0.48, 0.88, 1)
GREEN = (0.12, 0.62, 0.40, 1)
WHITE = (0.92, 0.94, 0.98, 1)
MUTED = (0.64, 0.70, 0.78, 1)

COMMON_WORDS = [
    "print", "input", "range", "len", "str", "int", "float", "list",
    "dict", "tuple", "set", "open", "self", "super", "enumerate",
    "zip", "sum", "min", "max", "sorted", "map", "filter", "type",
    "isinstance", "Exception", "ValueError", "FileNotFoundError",
    "True", "False", "None", "import", "from", "class", "def",
    "return", "if", "elif", "else", "for", "while", "try", "except",
    "finally", "with", "as", "break", "continue", "pass", "lambda"
]


def ui_label(text, size=13, color=WHITE, **kwargs):
    w = Label(text=text, font_size=dp(size), color=color,
              halign="left", valign="middle", **kwargs)
    w.bind(size=lambda obj, val: setattr(obj, "text_size", val))
    return w


class MKIButton(Button):
    def __init__(self, **kwargs):
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_color", BLUE)
        kwargs.setdefault("color", WHITE)
        kwargs.setdefault("font_size", dp(12))
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("height", dp(40))
        super().__init__(**kwargs)


class MKIIDEV4(App):
    def build(self):
        self.title = APP_NAME
        Window.clearcolor = BG
        self.current_file = None
        self.open_tabs = []
        self.tabs = {}
        self.active_tab_key = None
        self.llm = None
        self.model_path = None
        self.ai_busy = False
        self.editor = None
        self.output = None
        self.file_grid = None
        self.ai_chat = None
        self.ai_input = None
        self.model_status = None
        self.package_log = None
        self.terminal_output = None
        self.terminal_input = None
        self.terminal_namespace = {'__name__': '__main__'}
        self.terminal_history = []
        self.theme_mode = "dark"
        self.screens = ScreenManager()

        root = BoxLayout(orientation="vertical", spacing=0)

        # VS Code-inspired title bar
        titlebar = BoxLayout(size_hint_y=None, height=dp(42),
                             padding=[dp(10), 0], spacing=dp(8))
        titlebar.add_widget(ui_label("MKI PYTHON IDE", 15))
        titlebar.add_widget(ui_label("V4.0", 11, GREEN,
                                     size_hint_x=None, width=dp(42)))
        titlebar.add_widget(ui_label("Android • Offline AI", 10, MUTED))
        theme_button = MKIButton(
            text="Light mode", size_hint_x=None, width=dp(92),
            height=dp(32), background_color=PANEL
        )
        theme_button.bind(on_release=lambda *_: self.toggle_theme())
        titlebar.add_widget(theme_button)
        root.add_widget(titlebar)

        # Compact activity/navigation bar
        nav = GridLayout(cols=5, size_hint_y=None, height=dp(38), spacing=dp(1))
        nav.background_color = PANEL
        for title, target in [
            ("Explorer", "code"), ("AI", "ai"), ("Files", "files"),
            ("Extensions", "pip"), ("Tools", "tools")
        ]:
            b = MKIButton(text=title, height=dp(36), background_color=PANEL)
            b.bind(on_release=lambda _b, t=target: self.go(t))
            nav.add_widget(b)
        root.add_widget(nav)

        # Main workbench: project explorer at left, editor/workspace at right.
        workspace = BoxLayout(orientation="horizontal", spacing=dp(1))
        sidebar = BoxLayout(orientation="vertical", size_hint_x=None,
                            width=dp(96), padding=[dp(3), dp(5)], spacing=dp(4))
        sidebar.add_widget(ui_label("EXPLORER", 10, MUTED,
                                    size_hint_y=None, height=dp(24)))
        self.sidebar_files = GridLayout(cols=1, spacing=dp(3), size_hint_y=None)
        self.sidebar_files.bind(minimum_height=self.sidebar_files.setter("height"))
        sidebar_scroll = ScrollView()
        sidebar_scroll.add_widget(self.sidebar_files)
        sidebar.add_widget(sidebar_scroll)
        new_btn = MKIButton(text="+ New", height=dp(34), background_color=GREEN)
        new_btn.bind(on_release=lambda *_: self.create_file())
        sidebar.add_widget(new_btn)
        workspace.add_widget(sidebar)

        self.screens.add_widget(self.make_code_screen())
        self.screens.add_widget(self.make_ai_screen())
        self.screens.add_widget(self.make_files_screen())
        self.screens.add_widget(self.make_pip_screen())
        self.screens.add_widget(self.make_tools_screen())
        workspace.add_widget(self.screens)
        root.add_widget(workspace)

        # VS Code-like status bar
        status = BoxLayout(size_hint_y=None, height=dp(24),
                           padding=[dp(7), 0], spacing=dp(8))
        status.add_widget(ui_label("● MKI", 10, GREEN))
        status.add_widget(ui_label("Python", 10, WHITE))
        status.add_widget(ui_label("UTF-8", 10, MUTED))
        status.add_widget(ui_label("Android", 10, MUTED))
        root.add_widget(status)

        Clock.schedule_once(lambda _dt: self.refresh_sidebar(), 0)
        return root

    def toggle_theme(self):
        """Switch the IDE between dark and light palettes."""
        global BG, PANEL, EDITOR_BG, WHITE, MUTED
        if self.theme_mode == "dark":
            self.theme_mode = "light"
            BG = (0.93, 0.95, 0.98, 1)
            PANEL = (0.84, 0.88, 0.93, 1)
            EDITOR_BG = (0.98, 0.985, 0.995, 1)
            WHITE = (0.08, 0.11, 0.16, 1)
            MUTED = (0.32, 0.38, 0.46, 1)
        else:
            self.theme_mode = "dark"
            BG = (0.045, 0.055, 0.075, 1)
            PANEL = (0.095, 0.115, 0.15, 1)
            EDITOR_BG = (0.025, 0.035, 0.052, 1)
            WHITE = (0.92, 0.94, 0.98, 1)
            MUTED = (0.64, 0.70, 0.78, 1)

        Window.clearcolor = BG
        # Update the title-bar control to show the mode that can be selected.
        try:
            theme_button.text = "Light mode" if self.theme_mode == "dark" else "Dark mode"
        except Exception:
            pass
        # Repaint common widgets while keeping accent colors (blue/green).
        def repaint(widget):
            try:
                if isinstance(widget, TextInput):
                    if widget is self.editor or widget is self.ai_chat:
                        widget.background_color = EDITOR_BG
                        widget.foreground_color = WHITE
                    else:
                        widget.background_color = PANEL
                        widget.foreground_color = WHITE
                    widget.cursor_color = BLUE
                elif isinstance(widget, MKIButton):
                    if widget.background_color not in (BLUE, GREEN):
                        widget.background_color = PANEL
                    widget.color = WHITE
                elif isinstance(widget, Label):
                    # Preserve green status labels; update normal/muted labels.
                    if widget.color not in (GREEN, BLUE):
                        widget.color = MUTED if self.theme_mode == "light" else WHITE
            except Exception:
                pass
            for child in getattr(widget, "children", []):
                repaint(child)

        if getattr(self, "_root", None):
            repaint(self._root)
        for widget in (self.editor, self.ai_chat, self.output,
                       self.terminal_output, self.package_log):
            if widget is not None:
                try:
                    widget.background_color = EDITOR_BG if widget in (self.editor, self.ai_chat) else PANEL
                    widget.foreground_color = WHITE
                except Exception:
                    pass
        self.output.text = "Theme changed to " + self.theme_mode.upper() + " mode."
        if self.model_status:
            self.model_status.text = "Theme: " + self.theme_mode.upper() + " | " + (
                "Model loaded" if self.llm is not None else "Model not loaded"
            )

    def go(self, name):
        self.screens.current = name

    def make_editor_widget(self):
        starter = (
            "# MKI PYTHON IDE PRO V7.3\\n"
            "# Python syntax colors enabled when Pygments is available.\\n\\n"
            'name = "MKI"\\n'
            'print("Hello from", name)\\n'
        )
        common = dict(
            text=starter,
            multiline=True,
            input_type="text",
            write_tab=False,
            auto_indent=True,
            font_size=dp(15),
            background_color=EDITOR_BG,
            foreground_color=WHITE,
            cursor_color=BLUE,
            selection_color=(0.20, 0.42, 0.72, 0.65),
            padding=[dp(8), dp(8), dp(8), dp(8)],
            size_hint_y=0.68
        )

        # Use Kivy CodeInput + Pygments for Python token colors.
        # Fall back to TextInput if the optional highlighting components
        # are unavailable or incompatible with this Pydroid installation.
        try:
            from kivy.extras.highlight import KivyLexer
            widget = SmartIndentEditor(
                lexer=KivyLexer(),
                style="monokai",
                **common
            )
            self.syntax_colors_enabled = True
            # Some Kivy distributions expose a line-number toggle.
            if hasattr(widget, "show_line_numbers"):
                widget.show_line_numbers = True
            elif hasattr(widget, "line_numbers"):
                try:
                    widget.line_numbers = True
                except Exception:
                    pass
            return widget
        except Exception:
            self.syntax_colors_enabled = False
            return SmartIndentEditor(**common)

    def make_code_screen(self):
        screen = Screen(name="code")
        box = BoxLayout(orientation="vertical", spacing=dp(2))

        # File tab strip
        self.tab_bar = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(34), spacing=dp(2))
        self.tab_bar.add_widget(ui_label("  ●  welcome.py", 11, WHITE))
        box.add_widget(self.tab_bar)

        # Horizontally scrollable toolbar: buttons never overlap on narrow phones.
        toolbar_scroll = ScrollView(
            size_hint_y=None, height=dp(40),
            do_scroll_x=True, do_scroll_y=False,
            bar_width=dp(2), scroll_type=["bars", "content"]
        )
        row = BoxLayout(
            orientation="horizontal", size_hint=(None, 1),
            width=dp(14 * 78), spacing=dp(3), padding=[dp(2), dp(2)]
        )
        for title, fn in [
            ("New", self.new_file), ("Open", self.open_file),
            ("Save", self.save_file), ("Run ▶", self.run_code),
            ("Find", self.search_in_file), ("Replace", self.replace_in_file),
            ("Go Line", self.go_to_line), ("Snippets", self.open_snippets),
            ("Format", self.format_code),
            ("Comment", self.toggle_comment), ("Duplicate", self.duplicate_line),
            ("Backup", self.backup_file), ("Restore", self.restore_backup),
            ("Project Find", self.search_project), ("Symbols", self.show_symbols)
        ]:
            b = MKIButton(
                text=title, size_hint_x=None, width=dp(75),
                height=dp(35), background_color=PANEL
            )
            b.bind(on_release=lambda _b, f=fn: f())
            row.add_widget(b)
        toolbar_scroll.add_widget(row)
        box.add_widget(toolbar_scroll)

        self.editor = self.make_editor_widget()
        self.active_tab_key = "Untitled 1"
        self.tabs = {
            self.active_tab_key: {"path": None, "text": self.editor.text}
        }
        self.update_tab()

        # Editor + live line-number gutter.
        editor_row = BoxLayout(orientation="horizontal", spacing=dp(1),
                               size_hint_y=1)
        self.line_number_scroll = ScrollView(
            size_hint_x=None, width=dp(38), do_scroll_x=False,
            do_scroll_y=True, bar_width=0
        )
        self.line_number_label = Label(
            text="1", color=(0.48, 0.55, 0.64, 1),
            font_size=dp(13),
            halign="right", valign="top",
            size_hint=(1, None), padding=(dp(3), dp(8))
        )
        self.line_number_scroll.add_widget(self.line_number_label)
        editor_row.add_widget(self.line_number_scroll)
        editor_row.add_widget(self.editor)
        box.add_widget(editor_row)
        self.editor.bind(text=self.refresh_line_numbers)
        self.editor.bind(scroll_y=self.sync_line_number_scroll)
        self.editor.bind(text=self.update_bracket_status)
        self.editor.bind(cursor=self.update_bracket_status)
        self.bracket_status = ui_label(
            "Brackets: ready", 10, MUTED,
            size_hint_y=None, height=dp(20)
        )
        box.add_widget(self.bracket_status)
        Clock.schedule_once(lambda _dt: self.refresh_line_numbers(), 0)
        Clock.schedule_once(lambda _dt: self.update_bracket_status(), 0)

        box.add_widget(ui_label("Python colors: Monokai  •  Enter = new line",
                                9, MUTED, size_hint_y=None, height=dp(18)))

        row2 = GridLayout(cols=4, size_hint_y=None, height=dp(36), spacing=dp(2))
        for title, fn in [
            ("Check", self.check_code), ("Debug", self.debug_code),
            ("Complete", self.autocomplete), ("AI", self.generate_from_editor)
        ]:
            b = MKIButton(text=title, height=dp(34), background_color=PANEL)
            b.bind(on_release=lambda _b, f=fn: f())
            row2.add_widget(b)
        box.add_widget(row2)

        self.output = TextInput(
            text="Ready. Open a file or start coding.",
            readonly=True, multiline=True, font_size=dp(10),
            background_color=PANEL, foreground_color=WHITE,
            size_hint_y=0.24
        )
        box.add_widget(self.output)
        screen.add_widget(box)
        return screen

    def refresh_sidebar(self):
        if not hasattr(self, "sidebar_files") or self.sidebar_files is None:
            return
        self.sidebar_files.clear_widgets()
        try:
            files = sorted(p for p in PROJECT_DIR.rglob("*") if p.is_file())
        except Exception:
            files = []
        if not files:
            self.sidebar_files.add_widget(ui_label("No files", 9, MUTED))
        for path in files[:100]:
            name = path.name
            b = MKIButton(text=name, height=dp(30), font_size=dp(9),
                          background_color=(0.10, 0.12, 0.16, 1))
            b.bind(on_release=lambda _b, p=path: self.load_file(p))
            self.sidebar_files.add_widget(b)

    def save_active_tab_state(self):
        if self.active_tab_key in self.tabs and self.editor is not None:
            self.tabs[self.active_tab_key]["text"] = self.editor.text
            self.tabs[self.active_tab_key]["path"] = self.current_file

    def update_tab(self):
        if not hasattr(self, "tab_bar") or self.tab_bar is None:
            return
        self.tab_bar.clear_widgets()
        for key, data in self.tabs.items():
            filename = data["path"].name if data.get("path") else key
            prefix = "● " if key == self.active_tab_key else "  "
            tab = MKIButton(
                text=prefix + filename,
                height=dp(32),
                size_hint_x=None,
                width=dp(max(92, min(180, len(filename) * 8 + 35))),
                background_color=(0.12, 0.22, 0.34, 1) if key == self.active_tab_key
                                 else (0.10, 0.12, 0.16, 1),
                font_size=dp(10)
            )
            tab.bind(on_release=lambda _b, tab_key=key: self.switch_tab(tab_key))
            self.tab_bar.add_widget(tab)
        add_tab = MKIButton(text="+", height=dp(32), size_hint_x=None, width=dp(36),
                            background_color=PANEL)
        add_tab.bind(on_release=lambda *_: self.new_file())
        self.tab_bar.add_widget(add_tab)

    def switch_tab(self, key):
        if key not in self.tabs or key == self.active_tab_key:
            return
        self.save_active_tab_state()
        self.active_tab_key = key
        data = self.tabs[key]
        self.current_file = data.get("path")
        self.editor.text = data.get("text", "")
        self.output.text = "Opened tab: " + (
            self.current_file.name if self.current_file else key
        )
        self.update_tab()
        self.go("code")

    def search_in_file(self):
        body = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(7))
        query = TextInput(hint_text="Find text in current editor",
                          multiline=False, size_hint_y=None, height=dp(42))
        body.add_widget(query)
        result = ui_label("", 11, MUTED)
        body.add_widget(result)
        find_btn = MKIButton(text="Find next")
        body.add_widget(find_btn)
        pop = Popup(title="Find", content=body, size_hint=(.88, .30))

        def find_next(*_):
            term = query.text
            if not term:
                result.text = "Type a word to search."
                return
            content = self.editor.text
            cursor = self.editor.cursor_index()
            pos = content.lower().find(term.lower(), cursor)
            if pos < 0:
                pos = content.lower().find(term.lower(), 0)
            if pos < 0:
                result.text = "No match found."
            else:
                self.editor.select_text(pos, pos + len(term))
                result.text = "Match found."
        find_btn.bind(on_release=find_next)
        pop.open()

    def replace_in_file(self):
        body = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(7))
        find_field = TextInput(hint_text="Find text", multiline=False,
                               size_hint_y=None, height=dp(40))
        replace_field = TextInput(hint_text="Replace with", multiline=False,
                                  size_hint_y=None, height=dp(40))
        result = ui_label("", 11, MUTED)
        body.add_widget(find_field)
        body.add_widget(replace_field)
        body.add_widget(result)
        row = GridLayout(cols=2, size_hint_y=None, height=dp(40), spacing=dp(4))
        one = MKIButton(text="Replace next")
        all_btn = MKIButton(text="Replace all")
        row.add_widget(one)
        row.add_widget(all_btn)
        body.add_widget(row)
        pop = Popup(title="Find and Replace", content=body, size_hint=(.9, .42))

        def replace_next(*_):
            old = find_field.text
            if not old:
                result.text = "Enter text to find."
                return
            content = self.editor.text
            cursor = self.editor.cursor_index()
            pos = content.find(old, cursor)
            if pos < 0:
                pos = content.find(old)
            if pos < 0:
                result.text = "No match found."
                return
            self.editor.select_text(pos, pos + len(old))
            self.editor.delete_selection()
            self.editor.insert_text(replace_field.text)
            result.text = "One match replaced."

        def replace_all(*_):
            old = find_field.text
            if not old:
                result.text = "Enter text to find."
                return
            content = self.editor.text
            count = content.count(old)
            if count == 0:
                result.text = "No match found."
                return
            self.editor.text = content.replace(old, replace_field.text)
            self.save_active_tab_state()
            result.text = str(count) + " replacement(s) made."

        one.bind(on_release=replace_next)
        all_btn.bind(on_release=replace_all)
        pop.open()

    def go_to_line(self):
        body = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(7))
        field = TextInput(hint_text="Line number", multiline=False,
                          input_filter="int", size_hint_y=None, height=dp(42))
        result = ui_label("", 11, MUTED)
        go_btn = MKIButton(text="Go to line")
        body.add_widget(field)
        body.add_widget(result)
        body.add_widget(go_btn)
        pop = Popup(title="Go to Line", content=body, size_hint=(.82, .30))

        def go(*_):
            try:
                target = int(field.text)
                lines = self.editor.text.splitlines(True)
                if target < 1 or target > max(1, len(lines)):
                    result.text = "Line number is outside this file."
                    return
                index = sum(len(line) for line in lines[:target - 1])
                self.editor.cursor = self.editor.get_cursor_from_index(index)
                self.editor.focus = True
                result.text = "Moved to line " + str(target)
                pop.dismiss()
            except Exception as exc:
                result.text = "Could not move: " + str(exc)

        go_btn.bind(on_release=go)
        pop.open()

    def open_snippets(self):
        """Show ready-to-insert Python control-flow examples."""
        examples = {
            "if": 'age = 18\n\nif age >= 18:\n    print("Adult")\n',
            "if / else": 'number = 7\n\nif number % 2 == 0:\n    print("Even")\nelse:\n    print("Odd")\n',
            "if / elif / else": 'score = 75\n\nif score >= 80:\n    print("Grade A")\nelif score >= 60:\n    print("Grade B")\nelse:\n    print("Try again")\n',
            "while": 'count = 1\n\nwhile count <= 5:\n    print(count)\n    count += 1\n',
            "for": 'for number in range(1, 6):\n    print(number)\n',
            "try / except": 'try:\n    number = int(input("Enter a number: "))\n    print(number)\nexcept ValueError:\n    print("Please enter a valid number")\n',
            "try / except / finally": 'try:\n    file = open("notes.txt", "r")\n    print(file.read())\nexcept FileNotFoundError:\n    print("File not found")\nfinally:\n    print("Finished")\n',
            "function": 'def greet(name):\n    print("Hello", name)\n\ngreet("MKI")\n',
            "class": 'class Student:\n    def __init__(self, name):\n        self.name = name\n\n    def show(self):\n        print(self.name)\n\nstudent = Student("MKI")\nstudent.show()\n',
            "break / continue": 'for number in range(1, 10):\n    if number == 3:\n        continue\n    if number == 7:\n        break\n    print(number)\n',
            "with open": 'with open("notes.txt", "w") as file:\n    file.write("Hello from MKI")\n',
            "match / case": 'command = "start"\n\nmatch command:\n    case "start":\n        print("Starting")\n    case "stop":\n        print("Stopping")\n    case _:\n        print("Unknown command")\n'
        }

        body = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(6))
        body.add_widget(ui_label(
            "Choose a Python example. It will be inserted at the editor cursor.",
            11, MUTED, size_hint_y=None, height=dp(35)
        ))
        grid = GridLayout(cols=2, spacing=dp(4), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        scroll = ScrollView()
        scroll.add_widget(grid)
        body.add_widget(scroll)
        pop = Popup(title="Python Code Snippets", content=body, size_hint=(.92, .82))

        for title, snippet in examples.items():
            btn = MKIButton(text=title, height=dp(40), background_color=PANEL)
            def insert_snippet(_btn, value=snippet):
                self.editor.insert_text(value)
                self.save_active_tab_state()
                self.output.text = "Inserted " + _btn.text + " example."
                pop.dismiss()
            btn.bind(on_release=insert_snippet)
            grid.add_widget(btn)
        pop.open()

    def make_ai_screen(self):
        screen = Screen(name="ai")
        box = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(4))
        box.add_widget(ui_label("OFFLINE AI ASSISTANT", 16))
        self.model_status = ui_label("Model: not loaded", 11, MUTED,
                                     size_hint_y=None, height=dp(24))
        box.add_widget(self.model_status)

        row = GridLayout(cols=4, size_hint_y=None, height=dp(40), spacing=dp(3))
        load = MKIButton(text="Load GGUF")
        load.bind(on_release=lambda *_: self.choose_model())
        unload = MKIButton(text="Unload", background_color=PANEL)
        unload.bind(on_release=lambda *_: self.unload_model())
        save = MKIButton(text="Save chat", background_color=GREEN)
        save.bind(on_release=lambda *_: self.save_ai_chat())
        clear = MKIButton(text="Clear", background_color=PANEL)
        clear.bind(on_release=lambda *_: self.clear_ai_chat())
        for button in (load, unload, save, clear):
            row.add_widget(button)
        box.add_widget(row)

        self.ai_chat = TextInput(
            text=("MKI V7.5 Offline AI\\n"
                  "Choose a GGUF model file to enable offline chat.\\n"
                  "The model file and llama_cpp runtime must be installed separately.\\n\\n"),
            readonly=True, multiline=True, font_size=dp(12),
            background_color=EDITOR_BG, foreground_color=WHITE,
            cursor_color=BLUE, padding=[dp(8), dp(8), dp(8), dp(8)]
        )
        box.add_widget(self.ai_chat)
        self.ai_input = TextInput(
            hint_text="Ask a Python question or describe a program...",
            multiline=True, size_hint_y=None, height=dp(75), font_size=dp(13)
        )
        box.add_widget(self.ai_input)
        row2 = GridLayout(cols=2, size_hint_y=None, height=dp(40), spacing=dp(4))
        ask = MKIButton(text="Ask AI")
        ask.bind(on_release=lambda *_: self.ask_ai())
        generate = MKIButton(text="Generate code")
        generate.bind(on_release=lambda *_: self.generate_code())
        row2.add_widget(ask)
        row2.add_widget(generate)
        box.add_widget(row2)
        screen.add_widget(box)
        return screen

    def make_files_screen(self):
        screen = Screen(name="files")
        box = BoxLayout(orientation="vertical", spacing=dp(4))
        box.add_widget(ui_label("PROJECT FILES", 16))
        row = GridLayout(cols=4, size_hint_y=None, height=dp(40), spacing=dp(3))
        for title, fn in [
            ("Refresh", self.refresh_files), ("New file", self.create_file),
            ("New folder", self.create_folder), ("Open folder", self.open_folder)
        ]:
            b = MKIButton(text=title)
            b.bind(on_release=lambda _b, f=fn: f())
            row.add_widget(b)
        box.add_widget(row)
        self.file_grid = GridLayout(cols=1, spacing=dp(3), size_hint_y=None)
        self.file_grid.bind(minimum_height=self.file_grid.setter("height"))
        scroll = ScrollView()
        scroll.add_widget(self.file_grid)
        box.add_widget(scroll)
        screen.add_widget(box)
        Clock.schedule_once(lambda _dt: self.refresh_files(), 0)
        return screen

    def make_pip_screen(self):
        screen = Screen(name="pip")
        box = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(5))
        box.add_widget(ui_label("PYTHON LIBRARY INSTALLER", 16))
        box.add_widget(ui_label(
            "Package compatibility depends on Android and Pydroid. "
            "Some packages need Pydroid repository plugins.", 11, MUTED
        ))
        self.package_name = TextInput(
            hint_text="Package name, e.g. requests",
            multiline=False, size_hint_y=None, height=dp(42)
        )
        box.add_widget(self.package_name)
        install = MKIButton(text="Install package")
        install.bind(on_release=lambda *_: self.install_package())
        box.add_widget(install)
        quick = GridLayout(cols=2, size_hint_y=None, height=dp(115), spacing=dp(4))
        for package in ["requests", "pillow", "numpy", "flask", "gtts", "pygame"]:
            b = MKIButton(text="Install " + package, height=dp(35))
            b.bind(on_release=lambda _b, p=package: self.install_named(p))
            quick.add_widget(b)
        box.add_widget(quick)
        self.package_log = TextInput(
            text="Installation log.", readonly=True, multiline=True,
            background_color=PANEL, foreground_color=WHITE, font_size=dp(11)
        )
        box.add_widget(self.package_log)
        screen.add_widget(box)
        return screen

    def make_tools_screen(self):
        screen = Screen(name="tools")
        scroll = ScrollView()
        box = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(5),
                        size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        box.add_widget(ui_label("DEBUGGER", 16))
        box.add_widget(ui_label(
            "Syntax checking uses Python's AST parser. Runtime debugging displays "
            "tracebacks and the source line where an exception occurred.", 11, MUTED
        ))
        box.add_widget(ui_label("TERMINAL", 16))
        self.terminal_input = TextInput(
            hint_text="Enter Python command, e.g. print(2 + 3)",
            multiline=False, size_hint_y=None, height=dp(42)
        )
        box.add_widget(self.terminal_input)
        terminal_buttons = GridLayout(
            cols=3, size_hint_y=None, height=dp(40), spacing=dp(4)
        )
        run = MKIButton(text="Run ▶")
        run.bind(on_release=lambda *_: self.run_terminal())
        clear = MKIButton(text="Clear")
        clear.bind(on_release=lambda *_: self.clear_terminal())
        history = MKIButton(text="History")
        history.bind(on_release=lambda *_: self.show_terminal_history())
        terminal_buttons.add_widget(run)
        terminal_buttons.add_widget(clear)
        terminal_buttons.add_widget(history)
        box.add_widget(terminal_buttons)
        self.terminal_output = TextInput(
            text="Limited terminal ready.", readonly=True, multiline=True,
            size_hint_y=None, height=dp(110), background_color=PANEL,
            foreground_color=WHITE, font_size=dp(11)
        )
        box.add_widget(self.terminal_output)

        box.add_widget(ui_label("APK BUILDER", 16))
        box.add_widget(ui_label(
            "Pydroid 3 does not provide the complete Android APK toolchain. "
            "Use Linux or a compatible cloud build environment:\n\n"
            "python -m pip install buildozer\n"
            "cd your_project\n"
            "buildozer init\n"
            "Edit buildozer.spec (requirements=kivy)\n"
            "buildozer -v android debug\n\n"
            "APK output is normally in bin/. See buildozer.readthedocs.io "
            "and python-for-android.readthedocs.io.", 11, WHITE
        ))
        box.add_widget(ui_label("OFFLINE AI NOTES", 16))
        box.add_widget(ui_label(
            "The model file is not bundled. Load a GGUF file from MKI_AI_Models. "
            "llama-cpp-python may not install on all Pydroid Android devices. "
            "Use small quantized models and check their licences.", 11, MUTED
        ))
        scroll.add_widget(box)
        screen.add_widget(scroll)
        return screen

    def update_bracket_status(self, *_args):
        """Find the matching bracket near the cursor and report its location."""
        if not hasattr(self, "bracket_status") or not self.editor:
            return
        text = self.editor.text or ""
        # Kivy can briefly report a cursor index beyond the current text
        # while Android keyboard edits/backspaces are being processed.
        try:
            cursor = int(self.editor.cursor_index())
        except Exception:
            cursor = len(text)
        cursor = max(0, min(cursor, len(text)))

        pairs = {"(": ")", "[": "]", "{": "}"}
        reverse = {v: k for k, v in pairs.items()}

        # Check bounds before indexing; prefer the character before the cursor.
        if cursor > 0 and text[cursor - 1] in "()[]{}":
            pos = cursor - 1
        elif cursor < len(text) and text[cursor] in "()[]{}":
            pos = cursor
        else:
            self.bracket_status.text = "Brackets: ready"
            self.bracket_status.color = MUTED
            return

        if pos < 0 or pos >= len(text) or text[pos] not in "()[]{}":
            self.bracket_status.text = "Brackets: ready"
            self.bracket_status.color = MUTED
            return

        char = text[pos]
        opening = char in pairs
        target = pairs[char] if opening else reverse[char]
        depth = 0
        step = 1 if opening else -1
        i = pos
        while 0 <= i < len(text):
            current = text[i]
            if opening:
                if current == char:
                    depth += 1
                elif current == target:
                    depth -= 1
                    if depth == 0:
                        match = i
                        break
            else:
                if current == char:
                    depth += 1
                elif current == target:
                    depth -= 1
                    if depth == 0:
                        match = i
                        break
            i += step
        else:
            self.bracket_status.text = f"Unmatched bracket: {char}"
            self.bracket_status.color = (1, 0.35, 0.30, 1)
            return

        line = text.count("\\n", 0, match) + 1
        last_newline = text.rfind("\\n", 0, match)
        column = match - last_newline
        self.bracket_status.text = f"Matched {char}{target}  •  partner at line {line}, column {column}"
        self.bracket_status.color = (0.30, 0.85, 0.55, 1)

    def refresh_line_numbers(self, *_args):
        """Redraw the numbered gutter whenever the editor text changes."""
        if not hasattr(self, "line_number_label") or self.editor is None:
            return
        count = max(1, self.editor.text.count("\\n") + 1)
        self.line_number_label.text = "\\n".join(str(i) for i in range(1, count + 1))
        line_height = dp(15) * 1.35
        self.line_number_label.height = max(
            self.editor.height, count * line_height + dp(16)
        )
        self.line_number_label.texture_update()

    def sync_line_number_scroll(self, _editor, value):
        """Keep the line-number gutter moving with the code editor."""
        if hasattr(self, "line_number_scroll"):
            self.line_number_scroll.scroll_y = value

    # ---------------- Editor helpers ----------------

    def editor_text(self):
        return self.editor.text

    def set_editor_text(self, value):
        self.editor.text = value

    def new_file(self):
        self.save_active_tab_state()
        number = 1
        while "Untitled " + str(number) in self.tabs:
            number += 1
        key = "Untitled " + str(number)
        self.tabs[key] = {"path": None, "text": "# New Python file\\n\\n"}
        self.active_tab_key = key
        self.current_file = None
        self.editor.text = self.tabs[key]["text"]
        self.output.text = "New editor tab created."
        self.update_tab()
        self.go("code")

    def save_file(self):
        if self.current_file is None:
            self.save_as()
            return
        try:
            self.current_file.write_text(self.editor_text(), encoding="utf-8")
            if self.active_tab_key in self.tabs:
                self.tabs[self.active_tab_key]["path"] = self.current_file
                self.tabs[self.active_tab_key]["text"] = self.editor_text()
            self.output.text = "Saved: " + str(self.current_file)
            self.refresh_files()
            self.refresh_sidebar()
            self.update_tab()
        except Exception:
            self.output.text = traceback.format_exc()

    def save_as(self):
        box = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(7))
        field = TextInput(text="main.py", multiline=False,
                          size_hint_y=None, height=dp(42))
        box.add_widget(ui_label("File name", 12))
        box.add_widget(field)
        save = MKIButton(text="Save")
        box.add_widget(save)
        pop = Popup(title="Save Python file", content=box, size_hint=(.85, .35))

        def action(*_):
            name = Path(field.text.strip()).name
            if not name:
                return
            if not name.endswith(".py"):
                name += ".py"
            self.current_file = PROJECT_DIR / name
            if self.active_tab_key in self.tabs:
                self.tabs[self.active_tab_key]["path"] = self.current_file
            pop.dismiss()
            self.save_file()
        save.bind(on_release=action)
        pop.open()

    def open_file(self):
        chooser = FileChooserListView(path=str(PROJECT_DIR), filters=["*.py", "*.txt"])
        box = BoxLayout(orientation="vertical", spacing=dp(4))
        box.add_widget(chooser)
        row = GridLayout(cols=2, size_hint_y=None, height=dp(42), spacing=dp(4))
        ok = MKIButton(text="Open")
        cancel = MKIButton(text="Cancel")
        row.add_widget(ok)
        row.add_widget(cancel)
        box.add_widget(row)
        pop = Popup(title="Open project file", content=box, size_hint=(.95, .9))

        def action(*_):
            if chooser.selection:
                self.load_file(Path(chooser.selection[0]))
                pop.dismiss()
        ok.bind(on_release=action)
        cancel.bind(on_release=pop.dismiss)
        pop.open()

    def open_folder(self):
        self.refresh_files()
        self.output.text = "Project folder: " + str(PROJECT_DIR) if self.output else ""

    def load_file(self, path):
        try:
            path = Path(path)
            # If this file is already open, activate its existing tab.
            for key, data in self.tabs.items():
                if data.get("path") == path:
                    self.switch_tab(key)
                    return

            self.save_active_tab_state()
            text = path.read_text(encoding="utf-8")
            key = path.name
            if key in self.tabs:
                key = path.stem + " (" + str(len(self.tabs) + 1) + ")" + path.suffix
            self.tabs[key] = {"path": path, "text": text}
            self.active_tab_key = key
            self.current_file = path
            self.editor.text = text
            self.go("code")
            self.output.text = "Opened: " + path.name
            self.update_tab()
        except Exception:
            self.output.text = traceback.format_exc()

    def create_folder(self):
        """Create a new folder inside the MKI project directory."""
        body = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(8))
        body.add_widget(ui_label("Folder name", 12, MUTED))
        field = TextInput(
            hint_text="e.g. MyProjects",
            multiline=False, size_hint_y=None, height=dp(42)
        )
        body.add_widget(field)
        status = ui_label("", 10, MUTED, size_hint_y=None, height=dp(24))
        body.add_widget(status)
        row = GridLayout(cols=2, size_hint_y=None, height=dp(40), spacing=dp(5))
        create = MKIButton(text="Create", background_color=GREEN)
        cancel = MKIButton(text="Cancel", background_color=PANEL)
        row.add_widget(create)
        row.add_widget(cancel)
        body.add_widget(row)
        popup = Popup(title="Create Project Folder", content=body, size_hint=(.88, .34))

        def do_create(*_):
            name = field.text.strip()
            if not name or name in (".", "..") or Path(name).name != name:
                status.text = "Enter a valid folder name (no / or \\)."
                return
            try:
                target = PROJECT_DIR / name
                target.mkdir(parents=False, exist_ok=False)
                popup.dismiss()
                self.refresh_files()
                self.refresh_sidebar()
                self.output.text = "Folder created: " + str(target)
            except FileExistsError:
                status.text = "A file or folder with that name already exists."
            except Exception as exc:
                status.text = "Could not create folder: " + str(exc)

        create.bind(on_release=do_create)
        cancel.bind(on_release=popup.dismiss)
        popup.open()

    def create_file(self):
        self.new_file()

    def run_code(self):
        self.save_active_tab_state()
        source = self.editor_text()
        try:
            compiled = compile(source, str(self.current_file or "<MKI editor>"), "exec")
        except Exception:
            self.output.text = traceback.format_exc()
            return

        self.output.text = "Program running...\n"

        def mki_input(prompt=""):
            event = threading.Event()
            answer = {"text": ""}

            def show_dialog(_dt):
                field = TextInput(
                    hint_text=str(prompt) or "Enter your answer",
                    multiline=False, size_hint_y=None, height=dp(45)
                )
                body = BoxLayout(orientation="vertical", spacing=dp(7), padding=dp(9))
                body.add_widget(ui_label(str(prompt) or "Enter input:", 12))
                body.add_widget(field)
                submit = MKIButton(text="Submit")
                body.add_widget(submit)
                pop = Popup(title="Python input()", content=body,
                            size_hint=(.88, .34), auto_dismiss=False)

                def finish(*_):
                    answer["text"] = field.text
                    pop.dismiss()
                    event.set()
                submit.bind(on_release=finish)
                field.bind(on_text_validate=finish)
                pop.open()
                field.focus = True

            Clock.schedule_once(show_dialog, 0)
            event.wait()
            return answer["text"]

        def worker():
            namespace = {"__name__": "__main__", "input": mki_input}
            stream = io.StringIO()
            try:
                with redirect_stdout(stream), redirect_stderr(stream):
                    exec(compiled, namespace, namespace)
                result = stream.getvalue() or "Program finished with no output."
            except Exception:
                result = stream.getvalue() + "\n" + traceback.format_exc()
            Clock.schedule_once(lambda _dt: setattr(self.output, "text", result), 0)

        threading.Thread(target=worker, daemon=True).start()

    def insert_newline(self):
        """Insert a newline at the current cursor position using an on-screen button."""
        if not self.editor:
            return
        self.editor.focus = True
        self.editor.insert_text("\\n")
        self.editor.focus = True

    def show_symbols(self):
        """List classes and functions in the current Python editor."""
        source = self.editor_text()
        body = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(6))
        info = ui_label("Classes and functions in the current file.", 10, MUTED,
                        size_hint_y=None, height=dp(24))
        body.add_widget(info)
        items = GridLayout(cols=1, spacing=dp(3), size_hint_y=None)
        items.bind(minimum_height=items.setter("height"))
        scroll = ScrollView()
        scroll.add_widget(items)
        body.add_widget(scroll)
        close = MKIButton(text="Close", size_hint_y=None, height=dp(38),
                          background_color=PANEL)
        body.add_widget(close)
        popup = Popup(title="Go to Symbol", content=body, size_hint=(.92, .82))

        try:
            tree = ast.parse(source)
            symbols = []
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.append((node.lineno, "Function", node.name))
                elif isinstance(node, ast.ClassDef):
                    symbols.append((node.lineno, "Class", node.name))
            symbols.sort(key=lambda item: item[0])
        except SyntaxError as exc:
            info.text = f"Syntax error at line {exc.lineno}; fix it to list symbols."
            symbols = []

        if not symbols:
            items.add_widget(ui_label("No classes or functions found.", 11, MUTED))
        else:
            for line_no, kind, name in symbols:
                button = MKIButton(
                    text=f"{kind}: {name}    —    line {line_no}",
                    height=dp(40), font_size=dp(11), background_color=PANEL
                )
                def jump(_button, number=line_no):
                    self.go_to_line_number(number)
                    popup.dismiss()
                button.bind(on_release=jump)
                items.add_widget(button)

        close.bind(on_release=popup.dismiss)
        popup.open()

    def search_project(self):
        """Search text across Python and text files in the project folder."""
        body = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(6))
        query = TextInput(
            hint_text="Search all project files...",
            multiline=False, size_hint_y=None, height=dp(42)
        )
        body.add_widget(query)
        status = ui_label("Searches .py and .txt files in MKI_Python_Projects.", 10, MUTED,
                          size_hint_y=None, height=dp(24))
        body.add_widget(status)
        results = GridLayout(cols=1, spacing=dp(3), size_hint_y=None)
        results.bind(minimum_height=results.setter("height"))
        scroll = ScrollView()
        scroll.add_widget(results)
        body.add_widget(scroll)
        close = MKIButton(text="Close", size_hint_y=None, height=dp(38),
                          background_color=PANEL)
        body.add_widget(close)
        popup = Popup(title="Find in Project", content=body, size_hint=(.96, .88))

        def run_search(*_):
            term = query.text.strip()
            results.clear_widgets()
            if not term:
                status.text = "Enter text to search."
                return
            status.text = "Searching project files..."
            matches = []
            try:
                for file_path in PROJECT_DIR.rglob("*"):
                    if not file_path.is_file() or file_path.suffix.lower() not in (".py", ".txt"):
                        continue
                    try:
                        with file_path.open("r", encoding="utf-8", errors="replace") as handle:
                            for line_no, line in enumerate(handle, 1):
                                if term.casefold() in line.casefold():
                                    preview = line.strip()
                                    if len(preview) > 100:
                                        preview = preview[:97] + "..."
                                    matches.append((file_path, line_no, preview))
                                    if len(matches) >= 200:
                                        break
                    except OSError:
                        continue
                    if len(matches) >= 200:
                        break
            except Exception as exc:
                status.text = "Search failed: " + str(exc)
                return

            if not matches:
                status.text = "No matches found."
                return
            status.text = f"Found {len(matches)} match(es). Tap a result to open its file."
            for file_path, line_no, preview in matches:
                relative = str(file_path.relative_to(PROJECT_DIR))
                button = MKIButton(
                    text=f"{relative}:{line_no}  |  {preview}",
                    height=dp(44), font_size=dp(10),
                    background_color=PANEL
                )
                def open_match(_button, selected=file_path, number=line_no):
                    self.load_file(selected)
                    Clock.schedule_once(lambda _dt: self.go_to_line_number(number), 0.15)
                    popup.dismiss()
                button.bind(on_release=open_match)
                results.add_widget(button)

        search_btn = MKIButton(text="Search", size_hint_y=None, height=dp(38))
        search_btn.bind(on_release=run_search)
        # Put the action above the results so it remains visible.
        body.add_widget(search_btn, index=2)
        close.bind(on_release=popup.dismiss)
        popup.open()

    def go_to_line_number(self, line_number):
        """Move editor cursor to the start of a one-based line number."""
        text = self.editor.text
        lines = text.splitlines(True)
        line_number = max(1, min(int(line_number), max(1, len(lines))))
        index = sum(len(line) for line in lines[:line_number - 1])
        self.editor.cursor = self.editor.get_cursor_from_index(index)
        self.editor.scroll_y = 0

    def backup_file(self):
        """Save a timestamped backup of the current editor contents."""
        try:
            PROJECT_DIR.mkdir(parents=True, exist_ok=True)
            original = self.current_file.name if self.current_file else "untitled.py"
            safe_name = Path(original).stem
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_dir = PROJECT_DIR / "Backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup_path = backup_dir / f"{safe_name}_{stamp}.bak"
            backup_path.write_text(self.editor_text(), encoding="utf-8")
            self.output.text = "Backup created successfully:\\n" + str(backup_path)
        except Exception:
            self.output.text = "Backup failed:\\n" + traceback.format_exc()

    def restore_backup(self):
        """Choose a .bak file and load its contents into the editor."""
        backup_dir = PROJECT_DIR / "Backups"
        if not backup_dir.exists() or not any(backup_dir.glob("*.bak")):
            self.output.text = "No backups found. Use Backup first."
            return
        chooser = FileChooserListView(path=str(backup_dir), filters=["*.bak"])
        body = BoxLayout(orientation="vertical", spacing=dp(4), padding=dp(5))
        body.add_widget(ui_label("Choose a backup. Current editor text will be replaced.", 11, MUTED))
        body.add_widget(chooser)
        row = GridLayout(cols=2, size_hint_y=None, height=dp(40), spacing=dp(4))
        restore = MKIButton(text="Restore", background_color=GREEN)
        cancel = MKIButton(text="Cancel", background_color=PANEL)
        row.add_widget(restore)
        row.add_widget(cancel)
        body.add_widget(row)
        popup = Popup(title="Restore Code Backup", content=body, size_hint=(.96, .9))

        def do_restore(*_):
            if not chooser.selection:
                self.output.text = "Select a backup file first."
                return
            try:
                backup_path = Path(chooser.selection[0])
                recovered = backup_path.read_text(encoding="utf-8")
                self.editor.text = recovered
                self.save_active_tab_state()
                popup.dismiss()
                self.output.text = "Backup restored from: " + backup_path.name
            except Exception:
                self.output.text = "Restore failed:\\n" + traceback.format_exc()

        restore.bind(on_release=do_restore)
        cancel.bind(on_release=popup.dismiss)
        popup.open()

    def toggle_comment(self):
        """Toggle # on the current line or selected lines."""
        editor = self.editor
        text = editor.text
        start, end = sorted((editor.selection_from, editor.selection_to))
        if start == end:
            start = text.rfind("\\n", 0, editor.cursor_index()) + 1
            end = text.find("\\n", editor.cursor_index())
            if end < 0:
                end = len(text)
        else:
            # Include the complete final selected line.
            newline = text.find("\\n", end)
            if newline >= 0:
                end = newline

        first = text.rfind("\\n", 0, start) + 1
        last_break = text.rfind("\\n", 0, end)
        last = last_break + 1 if last_break >= 0 else 0
        if end == len(text):
            last = last_break + 1 if last_break >= 0 else 0
        segment = text[first:end]
        lines = segment.splitlines(True)
        nonblank = [line for line in lines if line.strip()]
        remove = bool(nonblank) and all(line.lstrip().startswith("#") for line in nonblank)

        updated = []
        for line in lines:
            ending = "\\n" if line.endswith("\\n") else ""
            body = line[:-1] if ending else line
            if not body.strip():
                updated.append(line)
            elif remove:
                pos = len(body) - len(body.lstrip(" "))
                if body[pos:pos + 1] == "#":
                    body = body[:pos] + body[pos + 1:]
                    if body[pos:pos + 1] == " ":
                        body = body[:pos] + body[pos + 1:]
                updated.append(body + ending)
            else:
                pos = len(body) - len(body.lstrip(" "))
                updated.append(body[:pos] + "# " + body[pos:] + ending)

        new_text = text[:first] + "".join(updated) + text[end:]
        old_cursor = editor.cursor_index()
        editor.text = new_text
        delta = len(new_text) - len(text)
        new_cursor = max(0, min(len(new_text), old_cursor + delta))
        editor.cursor = editor.get_cursor_from_index(new_cursor)
        self.save_active_tab_state()
        self.output.text = "COMMENT UPDATED — " + ("Comments removed." if remove else "Comments added.")

    def duplicate_line(self):
        """Duplicate the current editor line."""
        editor = self.editor
        text = editor.text
        cursor = editor.cursor_index()
        start = text.rfind("\\n", 0, cursor) + 1
        end = text.find("\\n", cursor)
        if end < 0:
            end = len(text)
            line = text[start:end]
            insertion = "\\n" + line
            new_text = text[:end] + insertion
            new_cursor = end + len(insertion)
        else:
            line = text[start:end + 1]
            new_text = text[:end + 1] + line + text[end + 1:]
            new_cursor = cursor + len(line)
        editor.text = new_text
        editor.cursor = editor.get_cursor_from_index(min(len(new_text), new_cursor))
        self.save_active_tab_state()
        self.output.text = "DUPLICATE LINE — Current line copied."

    def format_code(self):
        """Conservatively tidy Python whitespace without changing program logic."""
        source = self.editor_text()
        lines = source.expandtabs(4).splitlines()
        formatted = []
        blank_pending = False

        for line in lines:
            # Remove trailing whitespace while preserving intentional indentation.
            clean = line.rstrip()
            if not clean.strip():
                # Keep at most one empty line between code blocks.
                if formatted:
                    blank_pending = True
                continue

            if blank_pending and formatted:
                formatted.append("")
            blank_pending = False

            # Preserve indentation depth; normalize each indentation unit to spaces.
            leading_count = len(clean) - len(clean.lstrip(" "))
            body = clean[leading_count:]
            formatted.append((" " * leading_count) + body)

        result = "\\n".join(formatted).strip("\\n")
        if result:
            result += "\\n"

        self.editor.text = result
        self.save_active_tab_state()
        self.output.text = (
            "FORMAT COMPLETE\\n"
            "• Tabs converted to four spaces\\n"
            "• Trailing spaces removed\\n"
            "• Extra blank lines reduced\\n"
            "• Final newline normalized\\n\\n"
            "Note: This formatter tidies whitespace; it does not rewrite "
            "Python logic or automatically repair every indentation error."
        )

    def check_code(self):
        try:
            ast.parse(self.editor_text())
            self.output.text = "Syntax check passed."
        except SyntaxError as e:
            self.output.text = (
                "Syntax error at line " + str(e.lineno) + ", column " +
                str(e.offset) + ": " + str(e.msg) + "\n\n" + traceback.format_exc()
            )

    def debug_code(self):
        """Trace executed source lines and capture local variable values."""
        self.save_active_tab_state()
        source = self.editor_text()
        filename = str(self.current_file or "<MKI debugger>")
        try:
            compiled = compile(source, filename, "exec")
        except SyntaxError as exc:
            self.output.text = (
                "DEBUGGER — SYNTAX ERROR\\n"
                f"Line: {exc.lineno}, column: {exc.offset}\\n"
                f"Reason: {exc.msg}\\n\\n{traceback.format_exc()}"
            )
            return

        self.output.text = "Debugger running...\\n"

        def worker():
            trace_lines = []
            namespace = {"__name__": "__main__"}
            old_trace = sys.gettrace()
            source_lines = source.splitlines()
            max_events = 250

            def tracer(frame, event, arg):
                if event == "line" and frame.f_code.co_filename == filename:
                    line_no = frame.f_lineno
                    line_text = source_lines[line_no - 1].strip() if 0 < line_no <= len(source_lines) else ""
                    values = []
                    for key, value in list(frame.f_locals.items())[:8]:
                        if key.startswith("__"):
                            continue
                        try:
                            shown = repr(value)
                        except Exception:
                            shown = "<unavailable>"
                        if len(shown) > 90:
                            shown = shown[:87] + "..."
                        values.append(f"{key}={shown}")
                    bp = " [BREAKPOINT]" if "# breakpoint" in line_text else ""
                    trace_lines.append(
                        f"Step {len(trace_lines) + 1} | Line {line_no}{bp}\\n"
                        f"  {line_text or '<blank line>'}\\n"
                        f"  Variables: {', '.join(values) if values else '(none)'}"
                    )
                    if len(trace_lines) >= max_events:
                        raise RuntimeError("Stopped after 250 steps (debug safety limit).")
                return tracer

            error = ""
            try:
                sys.settrace(tracer)
                exec(compiled, namespace, namespace)
            except Exception:
                error = traceback.format_exc()
            finally:
                sys.settrace(old_trace)

            report = (
                "MKI PYTHON DEBUGGER — TRACE REPORT\\n"
                f"Executed steps: {len(trace_lines)}\\n"
                "Breakpoint marker: add # breakpoint at the end of a source line.\\n\\n"
            )
            report += "\\n\\n".join(trace_lines) if trace_lines else "No executable lines captured."
            report += "\\n\\nRUNTIME ERROR\\n" + error if error else "\\n\\nDebug session finished."
            Clock.schedule_once(lambda _dt: setattr(self.output, "text", report), 0)

        threading.Thread(target=worker, daemon=True).start()

    # ---------------- Smart autocomplete ----------------

    def autocomplete(self):
        text = self.editor_text()
        cursor = self.editor.cursor_index()
        before = text[:cursor]
        match = re.search(r"[A-Za-z_][A-Za-z0-9_]*$", before)
        prefix = match.group(0) if match else ""
        pool = sorted(set(keyword.kwlist + COMMON_WORDS + [
            "abs", "all", "any", "bin", "bool", "bytes", "callable",
            "chr", "dir", "divmod", "eval", "exec", "format", "getattr",
            "hasattr", "hash", "help", "hex", "id", "iter", "next",
            "oct", "ord", "pow", "property", "repr", "reversed",
            "round", "slice", "staticmethod", "super", "vars",
            "math", "random", "os", "sys", "json", "time", "datetime",
            "pathlib", " tkinter", " kivy", "pygame", "requests", "numpy"
        ]))
        suggestions = [w for w in pool if w.startswith(prefix) and w != prefix]
        if not suggestions:
            suggestions = pool[:]
        suggestions = suggestions[:80]

        box = BoxLayout(orientation="vertical", spacing=dp(4), padding=dp(5))
        spinner = Spinner(
            text=suggestions[0] if suggestions else "print",
            values=suggestions or ["print"],
            size_hint_y=None, height=dp(43)
        )
        box.add_widget(ui_label("Suggestions for: " + (prefix or "Python"), 11, MUTED))
        box.add_widget(spinner)
        insert = MKIButton(text="Insert suggestion")
        box.add_widget(insert)
        pop = Popup(title="Smart Auto Complete", content=box, size_hint=(.88, .32))

        def do_insert(*_):
            if match:
                # Remove the partially typed word, then insert the selected completion.
                self.editor.delete_selection()
                self.editor.select_text(match.start(), cursor)
                self.editor.delete_selection()
            self.editor.insert_text(spinner.text)
            pop.dismiss()
        insert.bind(on_release=do_insert)
        pop.open()

    # ---------------- Multiple project files ----------------

    def refresh_files(self):
        if not self.file_grid:
            return
        self.refresh_sidebar()
        self.file_grid.clear_widgets()
        paths = sorted(p for p in PROJECT_DIR.rglob("*") if p.is_file())
        if not paths:
            self.file_grid.add_widget(ui_label("No project files yet.", 12, MUTED))
        for path in paths:
            relative = str(path.relative_to(PROJECT_DIR))
            b = MKIButton(text=relative, background_color=PANEL)
            b.bind(on_release=lambda _b, p=path: self.load_file(p))
            self.file_grid.add_widget(b)

    # ---------------- Package installer ----------------

    def install_named(self, package):
        self.package_name.text = package
        self.install_package()

    def install_package(self):
        package = self.package_name.text.strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", package):
            self.package_log.text = "Enter a valid package name."
            return
        self.package_log.text = "Installing " + package + "...\n"

        def worker():
            try:
                p = subprocess.run(
                    [sys.executable, "-m", "pip", "install", package],
                    capture_output=True, text=True, timeout=600
                )
                result = (p.stdout or "") + "\n" + (p.stderr or "")
                result = ("INSTALL SUCCESS\n" if p.returncode == 0 else "INSTALL FAILED\n") + result
            except Exception:
                result = traceback.format_exc()
            Clock.schedule_once(lambda _dt: setattr(self.package_log, "text", result), 0)
        threading.Thread(target=worker, daemon=True).start()

    # ---------------- Offline AI model + generation ----------------

    def choose_model(self):
        chooser = FileChooserListView(path=str(MODEL_DIR), filters=["*.gguf"])
        box = BoxLayout(orientation="vertical", spacing=dp(4))
        box.add_widget(ui_label("Select a .gguf file from your model folder.", 11, MUTED))
        box.add_widget(chooser)
        row = GridLayout(cols=2, size_hint_y=None, height=dp(41), spacing=dp(4))
        load = MKIButton(text="Load")
        cancel = MKIButton(text="Cancel")
        row.add_widget(load)
        row.add_widget(cancel)
        box.add_widget(row)
        pop = Popup(title="Load Offline AI", content=box, size_hint=(.96, .9))

        def action(*_):
            if chooser.selection:
                path = Path(chooser.selection[0])
                pop.dismiss()
                self.load_model(path)
        load.bind(on_release=action)
        cancel.bind(on_release=pop.dismiss)
        pop.open()

    def load_model(self, path):
        if self.ai_busy:
            self.ai_chat.text += "\\nWait for the current AI task to finish before loading another model.\\n"
            return
        self.model_status.text = "Loading " + path.name + "..."
        self.ai_chat.text += "\\nLoading local model: " + path.name + "\\n"

        def worker():
            try:
                from llama_cpp import Llama
                model = Llama(
                    model_path=str(path),
                    n_ctx=2048,
                    n_threads=2,
                    n_batch=128,
                    verbose=False
                )
                status = "Loaded: " + path.name
                msg = "Model loaded successfully. MKI AI is ready offline.\\n"
                def apply_model(_dt):
                    self.llm = model
                    self.model_path = path
                    self.model_status.text = status
                    self.append_ai_message(msg)
                Clock.schedule_once(apply_model, 0)
            except Exception as exc:
                detail = traceback.format_exc()
                def failed(_dt):
                    self.llm = None
                    self.model_path = None
                    self.model_status.text = "Model load failed"
                    self.append_ai_message(
                        "Could not load this GGUF model.\\n"
                        "Check that llama_cpp is installed and supports your Android/Pydroid build, "
                        "and that the GGUF file is valid.\\n\\n" + detail
                    )
                Clock.schedule_once(failed, 0)
        threading.Thread(target=worker, daemon=True).start()

    def append_ai_message(self, message):
        if not self.ai_chat:
            return
        self.ai_chat.text += message
        # Move the insertion point to the end and scroll to the latest reply.
        try:
            self.ai_chat.cursor = self.ai_chat.get_cursor_from_index(len(self.ai_chat.text))
        except Exception:
            pass
        Clock.schedule_once(lambda _dt: setattr(self.ai_chat, "scroll_y", 0), 0)

    def clear_ai_chat(self):
        if not self.ai_chat:
            return
        self.ai_chat.text = "MKI V7.5 Offline AI\\nChat cleared.\\n"
        try:
            self.ai_chat.cursor = self.ai_chat.get_cursor_from_index(len(self.ai_chat.text))
        except Exception:
            pass
        Clock.schedule_once(lambda _dt: setattr(self.ai_chat, "scroll_y", 0), 0)

    def save_ai_chat(self):
        if not self.ai_chat:
            return
        try:
            PROJECT_DIR.mkdir(parents=True, exist_ok=True)
            destination = PROJECT_DIR / "MKI_AI_Chat.txt"
            destination.write_text(self.ai_chat.text, encoding="utf-8")
            self.append_ai_message(
                "\\nChat saved successfully to:\\n" + str(destination) + "\\n"
            )
        except Exception as exc:
            self.append_ai_message("\\nCould not save chat: " + str(exc) + "\\n")

    def unload_model(self):
        self.llm = None
        self.model_path = None
        self.model_status.text = "Model: not loaded"
        self.append_ai_message("\\nModel unloaded.\\n")

    def ask_ai(self):
        prompt = self.ai_input.text.strip()
        if not prompt:
            return
        self.request_ai(prompt, "chat")

    def generate_code(self):
        prompt = self.ai_input.text.strip()
        if not prompt:
            self.ai_chat.text += "\nDescribe the Python program you want to generate in the box above.\n"
            return
        self.request_ai(
            "Write a complete runnable Python program for this request. "
            "Return code first and keep explanations brief:\n" + prompt,
            "generate"
        )

    def generate_from_editor(self):
        self.go("ai")
        self.ai_input.text = "Improve or generate code for this project:\n\n" + self.editor_text()

    def request_ai(self, prompt, mode):
        if self.llm is None:
            self.ai_chat.text += "\nNo model loaded. Load a compatible GGUF model first.\n"
            return
        if self.ai_busy:
            self.ai_chat.text += "\nAI is busy. Please wait.\n"
            return
        self.ai_busy = True
        self.ai_input.text = ""
        self.ai_chat.text += "\nYou: " + prompt + "\nMKI AI: Generating offline...\n"

        system = (
            "You are MKI, an expert Python coding assistant. "
            "Give correct, beginner-friendly Python help. "
            "When asked for code, return complete runnable code."
        )
        full_prompt = (
            system + "\n\nCurrent editor code:\n" + self.editor_text()[:4000] +
            "\n\nUser request:\n" + prompt + "\n\nAssistant:"
        )

        def worker():
            try:
                result = self.llm(
                    full_prompt, max_tokens=700, temperature=0.55,
                    stop=["\nUser:", "\nHuman:"]
                )
                answer = result["choices"][0]["text"].strip()
                if not answer:
                    answer = "The model returned an empty response."
            except Exception:
                answer = "AI error:\n" + traceback.format_exc()
            Clock.schedule_once(lambda _dt: self.finish_ai(answer, mode), 0)
        threading.Thread(target=worker, daemon=True).start()

    def finish_ai(self, answer, mode):
        self.ai_chat.text += answer + "\n"
        self.ai_busy = False
        if mode == "generate":
            box = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(6))
            box.add_widget(ui_label("Generated response. Insert it into the editor?", 12))
            row = GridLayout(cols=2, size_hint_y=None, height=dp(42), spacing=dp(4))
            yes = MKIButton(text="Replace editor")
            no = MKIButton(text="Cancel")
            row.add_widget(yes)
            row.add_widget(no)
            box.add_widget(row)
            pop = Popup(title="AI Code Generator", content=box, size_hint=(.88, .28))

            def insert(*_):
                # Prefer a fenced Python block if the model supplied one.
                match = re.search(r"```(?:python)?\s*(.*?)```", answer, re.S | re.I)
                generated = match.group(1).strip() if match else answer.strip()
                self.editor.text = generated + "\n"
                self.current_file = None
                self.go("code")
                self.output.text = "AI code inserted. Review it before running."
                pop.dismiss()
            yes.bind(on_release=insert)
            no.bind(on_release=pop.dismiss)
            pop.open()

    # ---------------- Interactive Python terminal ----------------

    def run_terminal(self):
        command = self.terminal_input.text.strip()
        if not command:
            return
        if command.lower() in ("clear", "cls"):
            self.clear_terminal()
            return

        self.terminal_history.append(command)
        self.terminal_input.text = ""
        self.terminal_output.text += f"\\n>>> {command}\\n"

        def worker():
            stream = io.StringIO()
            try:
                with redirect_stdout(stream), redirect_stderr(stream):
                    try:
                        result = eval(compile(command, "<MKI terminal>", "eval"),
                                      self.terminal_namespace, self.terminal_namespace)
                        if result is not None:
                            print(repr(result))
                    except SyntaxError:
                        exec(compile(command, "<MKI terminal>", "exec"),
                             self.terminal_namespace, self.terminal_namespace)
                output = stream.getvalue() or "(command completed)\\n"
            except Exception:
                output = stream.getvalue() + traceback.format_exc() + "\\n"

            def update(_dt):
                self.terminal_output.text += output
            Clock.schedule_once(update, 0)

        threading.Thread(target=worker, daemon=True).start()

    def clear_terminal(self):
        if self.terminal_output:
            self.terminal_output.text = "Interactive Python terminal cleared.\\n"
        self.terminal_namespace = {"__name__": "__main__"}

    def show_terminal_history(self):
        history_text = "\\n".join(
            f"{i + 1}. {cmd}" for i, cmd in enumerate(self.terminal_history)
        ) or "No commands yet."
        body = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(6))
        view = TextInput(text=history_text, readonly=True, multiline=True)
        body.add_widget(view)
        close = MKIButton(text="Close", size_hint_y=None, height=dp(38))
        body.add_widget(close)
        popup = Popup(title="Terminal History", content=body,
                      size_hint=(.9, .75))
        close.bind(on_release=popup.dismiss)
        popup.open()


if __name__ == "__main__":
    MKIIDEV4().run()
