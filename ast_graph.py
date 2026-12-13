try:
    import pydot
    PYDOT_AVAILABLE = True
except Exception:
    pydot = None
    PYDOT_AVAILABLE = False


from compiler import (
    TextNode,
    TagNode,
    LinkNode,
    CodeBlock,
    HeadingBlock,
    ParagraphBlock,
)


def _short(value: str, limit: int = 100) -> str:
    """
    Укорачивает строку для подписи узла графа.
    Также переводит множественные пробелы и переводы строк в одиночные пробелы.
    """

    s = str(value)
    s = " ".join(s.split())

    if len(s) > limit:
        return s[:limit - 1] + "…"

    return s


def build_dot(blocks):
    """
    Строит дерево разбора в виде pydot-графа.

    Возвращает объект pydot.Dot.
    """

    if not PYDOT_AVAILABLE:
        raise RuntimeError(
            "Библиотека pydot не установлена.\n"
            "Установите её командой: pip install pydot"
        )

    dot = pydot.Dot("ast", graph_type="digraph", rankdir="TB")
    dot.set_node_defaults(
        shape="box",
        fontname="Arial",
        fontsize="10",
    )

    counter = [0]

    def add_node(label: str) -> str:
        counter[0] += 1
        node_id = f"n{counter[0]}"
        safe_label = _short(label, 120).replace('"', "'")
        dot.add_node(pydot.Node(node_id, label=safe_label))
        return node_id

    def add_edge(parent: str, child: str):
        dot.add_edge(pydot.Edge(parent, child))

    def add_inline(parent: str, node):
        if isinstance(node, TextNode):
            child = add_node(f"Текст: {node.value if node.value else '(пусто)'}")
            add_edge(parent, child)

        elif isinstance(node, TagNode):
            child = add_node(f"Тег <{node.name}>")
            add_edge(parent, child)

            for item in node.children:
                add_inline(child, item)

        elif isinstance(node, LinkNode):
            child = add_node(f"Ссылка href={node.url}")
            add_edge(parent, child)

            for item in node.children:
                add_inline(child, item)

    def add_block(parent: str, block):
        if isinstance(block, CodeBlock):
            child = add_node(f"Блок кода: {block.content}")
            add_edge(parent, child)

        elif isinstance(block, HeadingBlock):
            child = add_node(f"Заголовок <h{block.level}>")
            add_edge(parent, child)

            for item in block.nodes:
                add_inline(child, item)

        elif isinstance(block, ParagraphBlock):
            child = add_node("Абзац")
            add_edge(parent, child)

            for item in block.nodes:
                add_inline(child, item)

    root = add_node("Документ")

    if not blocks:
        child = add_node("(пусто)")
        add_edge(root, child)
    else:
        for block in blocks:
            add_block(root, block)

    return dot


def render_png(dot, png_path: str):
    """
    Сохраняет граф в PNG с помощью Graphviz.

    Возвращает:
      (True, "")          если успешно
      (False, сообщение)  если ошибка
    """

    if not PYDOT_AVAILABLE:
        return False, "Библиотека pydot не установлена."

    try:
        dot.write_png(png_path)
        return True, ""
    except Exception as exc:
        return False, (
            "Не удалось создать PNG через Graphviz.\n"
            "Проверьте, установлен ли Graphviz и добавлен ли он в PATH.\n\n"
            f"Подробности: {exc}"
        )