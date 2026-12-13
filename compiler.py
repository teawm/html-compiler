import html
import re
from dataclasses import dataclass, field
from typing import List, Union, Dict, Any


# Регулярные выражения

HEADING_RE = re.compile(r"^(#{1,6})(?!#)\s*(.*)$")
LINK_RE = re.compile(r"\[([^\[\]]*)\]\(([^()]*)\)")


# AST-узлы

@dataclass
class TextNode:
    """Обычный текст"""
    value: str


@dataclass
class TagNode:
    """Тег с вложенными узлами"""
    name: str
    children: List["Node"]


@dataclass
class LinkNode:
    """Ссылка"""
    url: str
    children: List["Node"]


Node = Union[TextNode, TagNode, LinkNode]


# Блочные узлы

@dataclass
class CodeBlock:
    """Блок кода"""
    content: str


@dataclass
class HeadingBlock:
    """Заголовок уровня 1-6"""
    level: int
    nodes: List[Node]
    raw: str = ""


@dataclass
class ParagraphBlock:
    """Абзац"""
    nodes: List[Node]
    raw: str = ""


Block = Union[CodeBlock, HeadingBlock, ParagraphBlock]


# Результат компиляции

@dataclass
class CompileResult:
    source: str
    html: str
    blocks: List[Block]
    stats: Dict[str, Any]
    report: str
    errors: List[str] = field(default_factory=list)


# Вспомогательные функции

def is_supported_formatter(value: str) -> bool:
    """
    True, если последовательность является поддерживаемым разделителем.

    Поддерживаются:
      *      -> <i>
      **     -> <b>
      ***    -> <b><i>
      _      -> <u>
      ~      -> <s>
    """

    if not value:
        return False

    ch = value[0]

    if ch == "*":
        return len(value) in (1, 2, 3)

    if ch == "_":
        return len(value) == 1

    if ch == "~":
        return len(value) == 1

    return False


def safe_url(url: str) -> str:
    url = url.strip()
    compact = re.sub(r"\s+", "", url).lower()
    if re.match(r"^(javascript|data|vbscript):", compact):
        return "#"

    url = re.sub(r"\s+", " ", url).replace(" ", "%20")
    return html.escape(url, quote=True)


# Лексер разметки

def lex_inline(text: str, allow_links: bool = True):
    """
    Разбирает текст на токены.

    Примеры токенов:
      ("text", "обычный текст")
      ("formatter", "*")
      ("formatter", "**")
      ("formatter", "~")
      ("formatter", "_")
      ("link", "часть1", "часть2")
    """

    tokens = []
    buf = []
    i = 0
    n = len(text)

    def flush():
        if buf:
            tokens.append(("text", "".join(buf)))
            buf.clear()

    while i < n:
        ch = text[i]

        # Экранирование спецсимволов:
        # \* \_ \~ \[ \] \( \) \` \\ \#
        if ch == "\\" and i + 1 < n and text[i + 1] in "*_~[]()`\\#":
            buf.append(text[i + 1])
            i += 2
            continue

        # Ссылка
        if allow_links and ch == "[":
            m = LINK_RE.match(text, i)
            if m:
                flush()
                tokens.append(("link", m.group(1), m.group(2)))
                i = m.end()
                continue

        # Разделители: *, _, ~
        if ch in "*_~":
            flush()

            j = i
            while j < n and text[j] == ch:
                j += 1

            tokens.append(("formatter", text[i:j]))
            i = j
            continue

        # Обычный символ
        buf.append(ch)
        i += 1

    flush()
    return tokens


# Парсер разметки

class InlineParser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.memo = {}

    def parse(self) -> List[Node]:
        return self.parse_range(0, len(self.tokens))

    def parse_range(self, start: int, end: int) -> List[Node]:
        nodes = []
        i = start

        while i < end:
            tok = self.tokens[i]

            if tok[0] == "text":
                nodes.append(TextNode(tok[1]))
                i += 1
                continue

            if tok[0] == "link":
                _, part1, part2 = tok
                # [ссылка](текст)
                href = part1
                label = part2


                label_nodes = InlineParser(
                    lex_inline(label, allow_links=False)
                ).parse()

                nodes.append(LinkNode(href.strip(), label_nodes))
                i += 1
                continue

            value = tok[1]

            if not is_supported_formatter(value):
                nodes.append(TextNode(value))
                i += 1
                continue

            close_index = self.find_match(i, end)

            if close_index is None:
                nodes.append(TextNode(value))
                i += 1
            else:
                children = self.parse_range(i + 1, close_index)
                nodes.append(self.make_tag(value, children))
                i = close_index + 1

        return nodes

    def find_match(self, start: int, end: int):
        """
        Ищет закрывающий разделитель для открывающего разделителя.

        Например:
          **текст *курсив* текст**
        открывающий ** найдёт последний **.
        """

        key = (start, end)
        if key in self.memo:
            return self.memo[key]

        opening = self.tokens[start]
        if opening[0] != "formatter":
            self.memo[key] = None
            return None

        opening_value = opening[1]
        i = start + 1

        while i < end:
            tok = self.tokens[i]

            if tok[0] == "text":
                i += 1
                continue

            if tok[0] == "link":
                i += 1
                continue

            value = tok[1]

            if not is_supported_formatter(value):
                i += 1
                continue

            if value == opening_value:
                self.memo[key] = i
                return i

            # Попытка пропустить вложенный разделитель
            nested_close = self.find_match(i, end)
            if nested_close is None:
                i += 1
            else:
                i = nested_close + 1

        self.memo[key] = None
        return None

    def make_tag(self, formatter: str, children: List[Node]) -> TagNode:
        if formatter == "*":
            return TagNode("i", children)

        if formatter == "**":
            return TagNode("b", children)

        if formatter == "***":
            return TagNode("b", [TagNode("i", children)])

        if formatter == "_":
            return TagNode("u", children)

        if formatter == "~":
            return TagNode("s", children)

        return TagNode("span", children)


# Генерация HTML

def render_inline(nodes: List[Node]) -> str:
    out = []

    for node in nodes:
        if isinstance(node, TextNode):
            out.append(html.escape(node.value, quote=False))

        elif isinstance(node, TagNode):
            inner = render_inline(node.children)
            out.append(f"<{node.name}>{inner}</{node.name}>")

        elif isinstance(node, LinkNode):
            href = safe_url(node.url)
            inner = render_inline(node.children)
            out.append(f'<a href="{href}">{inner}</a>')

    return "".join(out)


def parse_inline(text: str) -> List[Node]:
    tokens = lex_inline(text, allow_links=True)
    return InlineParser(tokens).parse()


# Блочный парсер

def parse_blocks(source: str) -> List[Block]:
    """
    Разбирает исходный текст на блоки:
      - заголовки;
      - абзацы;
      - блоки кода.
    """

    lines = source.split("\n")
    blocks = []
    i = 0
    n = len(lines)

    while i < n:
        stripped = lines[i].strip()

        # Блок кода
        if stripped.startswith("```"):
            i += 1
            code_lines = []

            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1

            # Закрывающая строка ```, если она есть
            if i < n:
                i += 1

            blocks.append(CodeBlock("\n".join(code_lines)))
            continue

        # Заголовок
        m = HEADING_RE.match(stripped)
        if m:
            level = len(m.group(1))
            content = m.group(2).strip()
            nodes = parse_inline(content)
            blocks.append(HeadingBlock(level, nodes, content))
            i += 1
            continue

        # Пустая строка
        if stripped == "":
            i += 1
            continue

        # Абзац
        para_lines = []

        while i < n:
            s = lines[i].strip()

            if s == "" or s.startswith("```") or HEADING_RE.match(s):
                break

            para_lines.append(s)
            i += 1

        raw = " ".join(para_lines)
        nodes = parse_inline(raw)
        blocks.append(ParagraphBlock(nodes, raw))

    return blocks


# Генерация блочного HTML

def render_blocks(blocks: List[Block]) -> str:
    out = []

    for block in blocks:
        if isinstance(block, CodeBlock):
            code = html.escape(block.content, quote=False)
            out.append(f"<pre><code>{code}</code></pre>")

        elif isinstance(block, HeadingBlock):
            inner = render_inline(block.nodes)
            out.append(f"<h{block.level}>{inner}</h{block.level}>")

        elif isinstance(block, ParagraphBlock):
            inner = render_inline(block.nodes)
            out.append(f"<p>{inner}</p>")

    return "\n".join(out)


# Статистика / расчёты

def collect_stats(source: str, blocks: List[Block]) -> Dict[str, Any]:
    stats = {
        "source_len": len(source),
        "lines": source.count("\n") + 1,
        "blocks_total": 0,
        "headings_total": 0,
        "paragraphs_total": 0,
        "code_blocks_total": 0,
        "inline_nodes_total": 0,
        "text_nodes_total": 0,
        "links_total": 0,
        "text_chars_total": 0,
        "text_words_total": 0,
        "tag_counts": {
            "h1": 0,
            "h2": 0,
            "h3": 0,
            "h4": 0,
            "h5": 0,
            "h6": 0,
            "i": 0,
            "b": 0,
            "u": 0,
            "s": 0,
            "a": 0,
        },
    }

    def walk(nodes: List[Node]):
        for node in nodes:
            stats["inline_nodes_total"] += 1

            if isinstance(node, TextNode):
                stats["text_nodes_total"] += 1
                stats["text_chars_total"] += len(node.value)
                stats["text_words_total"] += len([w for w in node.value.split() if w])

            elif isinstance(node, TagNode):
                stats["tag_counts"].setdefault(node.name, 0)
                stats["tag_counts"][node.name] += 1
                walk(node.children)

            elif isinstance(node, LinkNode):
                stats["links_total"] += 1
                stats["tag_counts"]["a"] += 1
                walk(node.children)

    for block in blocks:
        stats["blocks_total"] += 1

        if isinstance(block, CodeBlock):
            stats["code_blocks_total"] += 1

        elif isinstance(block, HeadingBlock):
            stats["headings_total"] += 1
            key = f"h{block.level}"
            stats["tag_counts"].setdefault(key, 0)
            stats["tag_counts"][key] += 1
            walk(block.nodes)

        elif isinstance(block, ParagraphBlock):
            stats["paragraphs_total"] += 1
            walk(block.nodes)

    return stats


def format_report(source: str, html_text: str, stats: Dict[str, Any], errors: List[str]) -> str:
    lines = []

    lines.append("ОТЧЁТ О ТРАНСЛЯЦИИ")
    lines.append("=" * 60)
    lines.append("Исходный текст:")
    lines.append(source if source else "(пусто)")
    lines.append("")

    if stats:
        lines.append("Статистика:")
        lines.append(f"- Длина исходного текста: {stats.get('source_len', 0)}")
        lines.append(f"- Количество строк: {stats.get('lines', 0)}")
        lines.append(f"- Всего блоков: {stats.get('blocks_total', 0)}")
        lines.append(f"- Заголовков: {stats.get('headings_total', 0)}")
        lines.append(f"- Абзацев: {stats.get('paragraphs_total', 0)}")
        lines.append(f"- Блоков кода: {stats.get('code_blocks_total', 0)}")
        lines.append(f"- Ссылок: {stats.get('links_total', 0)}")
        lines.append(f"- Инлайн-узлов всего: {stats.get('inline_nodes_total', 0)}")
        lines.append(f"- Текстовых узлов: {stats.get('text_nodes_total', 0)}")
        lines.append(f"- Символов в текстовых узлах: {stats.get('text_chars_total', 0)}")
        lines.append(f"- Слов в текстовых узлах: {stats.get('text_words_total', 0)}")
        lines.append("")

        tag_counts = stats.get("tag_counts", {})
        nonzero_tags = {k: v for k, v in tag_counts.items() if v > 0}

        if nonzero_tags:
            lines.append("Использованные теги:")
            for tag, count in sorted(nonzero_tags.items()):
                lines.append(f"  <{tag}>: {count}")
        else:
            lines.append("Использованные теги: нет")
    else:
        lines.append("Статистика недоступна.")

    lines.append("")
    lines.append("HTML-результат:")
    lines.append(html_text if html_text else " ")
    lines.append("")
    lines.append("Ошибки:")

    if errors:
        for error in errors:
            lines.append(f"- {error}")
    else:
        lines.append("- нет")

    return "\n".join(lines)


# Главная функция компиляции

def compile_source(source: str) -> CompileResult:
    """
    Компилирует исходный текст в HTML, блоки, статистику и отчёт.

    Любая непредвиденная ошибка перехватывается и возвращается
    в списке errors, чтобы GUI не падал с трассировкой стека.
    """

    if source is None:
        source = ""

    errors = []

    try:
        blocks = parse_blocks(source)
        html_text = render_blocks(blocks)
        stats = collect_stats(source, blocks)
        report = format_report(source, html_text, stats, errors)

        return CompileResult(
            source=source,
            html=html_text,
            blocks=blocks,
            stats=stats,
            report=report,
            errors=errors,
        )

    except Exception as exc:
        error_message = f"Ошибка компиляции: {exc}"
        return CompileResult(
            source=source,
            html="",
            blocks=[],
            stats={},
            report="",
            errors=[error_message],
        )