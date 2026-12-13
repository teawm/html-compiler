import os
import tempfile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except Exception:
    PIL_AVAILABLE = False

import compiler
import ast_graph


# Информация об авторе и теме

AUTHOR = "Малышев Никита"
THEME = "Мини-компилятор простого языка разметки в HTML"


# Справка

HELP_TEXT = """
Формат ввода:

*текст*          -> <i>текст</i>
**текст**        -> <b>текст</b>
***текст***      -> <b><i>текст</i></b>

~текст~          -> <s>текст</s>
_текст_          -> <u>текст</u>

#Заголовок       -> <h1>Заголовок</h1>
##Заголовок      -> <h2>Заголовок</h2>
###Заголовок     -> <h3>Заголовок</h3>
####Заголовок    -> <h4>Заголовок</h4>
#####Заголовок   -> <h5>Заголовок</h5>
######Заголовок  -> <h6>Заголовок</h6>

Блок кода:

```
текст кода
```

Ссылка:

[ссылка](текст)
"""


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Мини-компилятор языка разметки")
        self.root.geometry("1200x800")
        self.root.minsize(950, 650)

        self.last_result = None
        self.last_dot_source = ""
        self.temp_png = None
        self.image_ref = None
        self.preview_tag_cache = {}
        self._preview_job = None

        self._build_menu()
        self._build_ui()

        self._set_status(
            "Готово. Введите текст слева. Расчёты: меню «Расчёты» или Ctrl+Enter."
        )

        # Горячая клавиша для запуска расчётов
        self.root.bind("<Control-Return>", lambda event: self.run_calculation())

    # Интерфейс

    def _build_menu(self):
        menubar = tk.Menu(self.root)

        menubar.add_command(label="Расчёты", command=self.run_calculation)
        menubar.add_command(label="Сохранить", command=self.save_results)
        menubar.add_command(label="Справка", command=self.show_help)
        menubar.add_command(label="Тема", command=self.show_theme)
        menubar.add_command(label="Автор", command=self.show_author)

        self.root.config(menu=menubar)

    def _build_ui(self):
        self.root.rowconfigure(0, weight=3)
        self.root.rowconfigure(1, weight=2)
        self.root.columnconfigure(0, weight=1)

        # Верхняя область: ввод и предпросмотр
        self.top_pane = tk.PanedWindow(self.root, orient="horizontal")
        self.top_pane.grid(row=0, column=0, sticky="nsew", padx=5, pady=3)

        left_frame = tk.Frame(self.top_pane)
        right_frame = tk.Frame(self.top_pane)

        self.top_pane.add(left_frame, stretch="always")
        self.top_pane.add(right_frame, stretch="always")

        # Левая часть
        left_frame.rowconfigure(1, weight=1)
        left_frame.columnconfigure(0, weight=1)

        tk.Label(left_frame, text="Исходный текст:").grid(
            row=0,
            column=0,
            sticky="w",
        )

        self.input_text = scrolledtext.ScrolledText(
            left_frame,
            wrap="word",
            undo=True,
        )
        self.input_text.grid(row=1, column=0, sticky="nsew")

        # Обновление предпросмотра с небольшой задержкой после ввода
        self.input_text.bind("<KeyRelease>", self._schedule_preview)

        # Правая часть
        right_frame.rowconfigure(1, weight=1)
        right_frame.columnconfigure(0, weight=1)

        tk.Label(right_frame, text="Предпросмотр:").grid(
            row=0,
            column=0,
            sticky="w",
        )

        self.preview_text = scrolledtext.ScrolledText(
            right_frame,
            wrap="word",
            state="disabled",
        )
        self.preview_text.grid(row=1, column=0, sticky="nsew")

        self._configure_preview_tags()

        self.preview_text.configure(state="normal")
        self.preview_text.insert("1.0", "Предпросмотр появится после ввода текста.")
        self.preview_text.configure(state="disabled")

        # Нижняя область
        self.notebook = ttk.Notebook(self.root)
        self.notebook.grid(row=1, column=0, sticky="nsew", padx=5, pady=3)

        self.html_text = self._add_readonly_tab("HTML результат", wrap="word")
        self.stats_text = self._add_readonly_tab("Расчёты", wrap="word")
        self.dot_text = self._add_readonly_tab("Дерево (DOT)", wrap="none")

        # Вкладка с графом
        self.graph_tab = tk.Frame(self.notebook)
        self.notebook.add(self.graph_tab, text="Граф")

        self.graph_label = tk.Label(
            self.graph_tab,
            text="Граф появится после расчёта.",
            anchor="nw",
            justify="left",
        )
        self.graph_label.pack(fill="both", expand=True)

        self.errors_text = self._add_readonly_tab("Ошибки", wrap="word")

        # Статусная строка
        self.status = tk.Label(
            self.root,
            text="",
            anchor="w",
            relief="sunken",
        )
        self.status.grid(row=2, column=0, sticky="ew")

    def _add_readonly_tab(self, title: str, wrap: str = "word"):
        frame = tk.Frame(self.notebook)
        text = scrolledtext.ScrolledText(frame, wrap=wrap, state="disabled")
        text.pack(fill="both", expand=True)
        self.notebook.add(frame, text=title)
        return text

    # Предпросмотр

    def _configure_preview_tags(self):
        """
        Базовые теги для предпросмотра.
        Остальные теги стилей создаются динамически,
        чтобы корректно комбинировать жирный, курсив,
        подчёркивание, зачёркивание и заголовки.
        """

        self.preview_text.tag_configure(
            "code",
            font=("Courier New", 11),
            background="#f2f2f2",
            lmargin1=20,
            lmargin2=20,
            rmargin=20,
        )

    def _empty_style(self):
        return {
            "heading": 0,
            "bold": False,
            "italic": False,
            "underline": False,
            "strike": False,
            "link": False,
        }

    def _get_style_tag(self, style):
        """
        Возвращает имя тега для текущего набора стилей.
        Если такой тег ещё не создан, создаёт его.
        """

        parts = []

        if style["heading"]:
            parts.append(f"h{style['heading']}")

        if style["bold"]:
            parts.append("b")

        if style["italic"]:
            parts.append("i")

        if style["underline"]:
            parts.append("u")

        if style["strike"]:
            parts.append("s")

        if style["link"]:
            parts.append("link")

        if parts:
            tag_name = "style_" + "_".join(parts)
        else:
            tag_name = "style_normal"

        if tag_name in self.preview_tag_cache:
            return tag_name

        # Размеры заголовков
        heading_sizes = {
            1: 22,
            2: 19,
            3: 16,
            4: 14,
            5: 13,
            6: 12,
        }

        size = heading_sizes.get(style["heading"], 12)

        font_styles = []

        if style["heading"] or style["bold"]:
            font_styles.append("bold")

        if style["italic"]:
            font_styles.append("italic")

        if font_styles:
            font = ("Arial", size, " ".join(font_styles))
        else:
            font = ("Arial", size, "normal")

        underline = style["underline"] or style["link"]
        overstrike = style["strike"]

        if style["link"]:
            self.preview_text.tag_configure(
                tag_name,
                font=font,
                underline=underline,
                overstrike=overstrike,
                foreground="#0645ad",
            )
        else:
            self.preview_text.tag_configure(
                tag_name,
                font=font,
                underline=underline,
                overstrike=overstrike,
            )

        self.preview_tag_cache[tag_name] = tag_name
        return tag_name

    def _show_preview(self, blocks):
        """
        Рисует упрощённый визуальный предпросмотр
        на основе блоков и инлайн-узлов.
        """

        self.preview_text.configure(state="normal")
        self.preview_text.delete("1.0", "end")

        if not blocks:
            self.preview_text.insert("1.0", "(пусто)")
            self.preview_text.configure(state="disabled")
            return

        for block in blocks:
            if isinstance(block, compiler.CodeBlock):
                self.preview_text.insert("end", block.content + "\n", "code")
                self.preview_text.insert("end", "\n")

            elif isinstance(block, compiler.HeadingBlock):
                style = self._empty_style()
                style["heading"] = block.level
                self._insert_preview_nodes(block.nodes, style)
                self.preview_text.insert("end", "\n\n")

            elif isinstance(block, compiler.ParagraphBlock):
                style = self._empty_style()
                self._insert_preview_nodes(block.nodes, style)
                self.preview_text.insert("end", "\n\n")

        self.preview_text.configure(state="disabled")

    def _insert_preview_nodes(self, nodes, style):
        for node in nodes:
            if isinstance(node, compiler.TextNode):
                tag_name = self._get_style_tag(style)
                self.preview_text.insert("end", node.value, tag_name)

            elif isinstance(node, compiler.TagNode):
                new_style = dict(style)

                if node.name == "b":
                    new_style["bold"] = True
                elif node.name == "i":
                    new_style["italic"] = True
                elif node.name == "u":
                    new_style["underline"] = True
                elif node.name == "s":
                    new_style["strike"] = True

                self._insert_preview_nodes(node.children, new_style)

            elif isinstance(node, compiler.LinkNode):
                new_style = dict(style)
                new_style["link"] = True
                self._insert_preview_nodes(node.children, new_style)

    def _schedule_preview(self, event=None):
        """
        Отложенное обновление предпросмотра,
        чтобы не пересчитывать на каждое нажатие клавиши.
        """

        if self._preview_job is not None:
            self.root.after_cancel(self._preview_job)

        self._preview_job = self.root.after(500, self._update_preview_only)

    def _update_preview_only(self):
        self._preview_job = None

        try:
            source = self.input_text.get("1.0", "end-1c")
            result = compiler.compile_source(source)
            self._show_preview(result.blocks)
        except Exception:
            # Для автообновления предпросмотра ошибки не показываем навязчиво.
            # Они будут показаны при обычном расчёте.
            pass

    # Меню: Автор, Тема, Справка

    def show_author(self):
        messagebox.showinfo("Автор", AUTHOR)

    def show_theme(self):
        messagebox.showinfo("Тема", THEME)

    def show_help(self):
        win = tk.Toplevel(self.root)
        win.title("Справка")
        win.geometry("750x620")
        win.transient(self.root)

        text = scrolledtext.ScrolledText(win, wrap="word")
        text.pack(fill="both", expand=True)

        text.insert("1.0", HELP_TEXT.strip())
        text.config(state="disabled")

    # ==================================================
    # Меню: Расчёты
    # ==================================================

    def run_calculation(self):
        try:
            if self._preview_job is not None:
                self.root.after_cancel(self._preview_job)
                self._preview_job = None

            source = self.input_text.get("1.0", "end-1c")

            result = compiler.compile_source(source)
            self.last_result = result

            self._show_preview(result.blocks)
            self._show_html(result.html)
            self._show_report(result)

            graph_warnings = self._build_graph(result.blocks)

            all_errors = list(result.errors) + graph_warnings
            self._show_errors(all_errors)

            if all_errors:
                self._set_status(
                    "Расчёты выполнены с предупреждениями. Смотрите вкладку «Ошибки»."
                )
                self.notebook.select(4)
            else:
                self._set_status("Расчёты успешно выполнены.")
                self.notebook.select(0)

        except Exception as exc:
            self._show_error("Ошибка расчётов", exc)

    # ==================================================
    # Меню: Запись результатов в файл
    # ==================================================

    def save_results(self):
        try:
            if self.last_result is None:
                self.run_calculation()

                if self.last_result is None:
                    return

            path = filedialog.asksaveasfilename(
                defaultextension=".txt",
                filetypes=[
                    ("Текстовый отчёт", "*.txt"),
                    ("Все файлы", "*.*"),
                ],
            )

            if not path:
                return

            report = self._build_full_report()

            with open(path, "w", encoding="utf-8") as f:
                f.write(report)

            self._set_status(f"Результаты сохранены в файл: {path}")
            messagebox.showinfo("Сохранение", f"Результаты сохранены в файл:\n{path}")

        except Exception as exc:
            self._show_error("Ошибка сохранения", exc)

    # ==================================================
    # Отображение результатов
    # ==================================================

    def _show_html(self, html_text: str):
        self._set_text(self.html_text, html_text if html_text else "(пусто)")

    def _show_report(self, result: compiler.CompileResult):
        if result.report:
            self._set_text(self.stats_text, result.report)
        else:
            message = "Отчёт недоступен.\n"

            if result.errors:
                message += "\n".join(result.errors)
            else:
                message += "Неизвестная ошибка."

            self._set_text(self.stats_text, message)

    def _show_errors(self, errors):
        if errors:
            self._set_text(self.errors_text, "\n".join(errors))
        else:
            self._set_text(self.errors_text, "Ошибок нет.")

    # Построение графа

    def _build_graph(self, blocks):
        warnings = []

        self.last_dot_source = ""
        self._set_text(self.dot_text, "")

        try:
            dot = ast_graph.build_dot(blocks)
            self.last_dot_source = dot.to_string()
            self._set_text(self.dot_text, self.last_dot_source)

            # Временный PNG-файл
            tmp = tempfile.NamedTemporaryFile(
                delete=False,
                suffix=".png",
                prefix="mini_ast_",
            )
            tmp.close()
            png_path = tmp.name

            ok, msg = ast_graph.render_png(dot, png_path)

            if ok:
                self.temp_png = png_path

                if PIL_AVAILABLE:
                    try:
                        img = Image.open(png_path)
                        img.thumbnail((1000, 1200))
                        photo = ImageTk.PhotoImage(img)
                        img.close()

                        self.image_ref = photo
                        self.graph_label.config(image=photo, text="")

                    except Exception as exc:
                        warnings.append(f"Не удалось отобразить изображение графа: {exc}")
                        self._set_graph_message(
                            f"PNG создан здесь:\n{png_path}\n\n"
                            "Отобразить изображение в окне не удалось."
                        )
                else:
                    warnings.append(
                        "Библиотека Pillow не установлена. "
                        "Изображение графа не отображается в окне."
                    )
                    self._set_graph_message(
                        f"PNG создан здесь:\n{png_path}\n\n"
                        "Чтобы видеть граф в окне, установите библиотеку:\n"
                        "sudo apt install python3-pil\n"
                        "или:\n"
                        "pip install pillow"
                    )
            else:
                warnings.append(msg)
                self._set_graph_message(
                    "Изображение графа недоступно.\n"
                    "Проверьте установку Graphviz.\n\n"
                    "DOT-код дерева можно посмотреть на вкладке «Дерево (DOT)»."
                )

        except Exception as exc:
            warnings.append(f"Ошибка построения графа: {exc}")
            self._set_text(self.dot_text, f"Не удалось построить дерево:\n{exc}")
            self._set_graph_message(
                "Не удалось построить граф.\n"
                "Установите библиотеку:\n"
                "pip install pydot\n\n"
                "Или системный пакет:\n"
                "sudo apt install python3-pydot\n\n"
                "Также установите программу Graphviz."
            )

        return warnings

    def _set_graph_message(self, message: str):
        self.image_ref = None
        self.graph_label.config(image="")
        self.graph_label.config(
            text=message,
            wraplength=800,
            justify="left",
        )

    # ==================================================
    # Полный отчёт для сохранения
    # ==================================================

    def _build_full_report(self) -> str:
        lines = []

        lines.append(f"Автор: {AUTHOR}")
        lines.append(f"Тема: {THEME}")
        lines.append("")

        if self.last_result is None:
            lines.append("Нет данных для сохранения.")
            return "\n".join(lines)

        if self.last_result.report:
            lines.append(self.last_result.report)
        else:
            lines.append("Отчёт компилятора недоступен.")

            if self.last_result.errors:
                lines.append("")
                lines.append("Ошибки:")
                for error in self.last_result.errors:
                    lines.append(f"- {error}")

        lines.append("")
        lines.append("Дерево разбора (DOT):")

        if self.last_dot_source:
            lines.append(self.last_dot_source)
        else:
            lines.append("Недоступно.")

        if self.temp_png and os.path.exists(self.temp_png):
            lines.append("")
            lines.append(f"Файл графа: {self.temp_png}")

        return "\n".join(lines)

    # ==================================================
    # Служебные функции
    # ==================================================

    def _set_text(self, widget, text: str):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _set_status(self, text: str):
        self.status.config(text=text)

    def _show_error(self, title: str, exc: Exception):
        message = str(exc)
        self._set_status(f"Ошибка: {message}")
        messagebox.showerror(title, message)

    def run(self):
        self.root.mainloop()