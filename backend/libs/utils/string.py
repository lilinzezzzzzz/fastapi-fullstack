import re


def mask_string(
    text: str,
    show_prefix: int = 4,
    show_suffix: int = 4,
    min_length: int = 8,
    mask: str = "...",
    max_visible: int | None = None,
) -> str:
    """字符串脱敏

    Args:
        text: 需要脱敏的字符串
        show_prefix: 显示前几位，默认 4
        show_suffix: 显示后几位，默认 4
        min_length: 最小长度阈值，低于此值只显示前 2 位
        mask: 脱敏占位符，默认 ...
        max_visible: 最大明文字符数，默认不限制

    Returns:
        脱敏后的字符串

    Examples:
        >>> mask_string("sk-abc123xyz789")
        'sk-a...z789'
        >>> mask_string("abc", show_prefix=2)
        'ab...'
    """
    if not text:
        return ""

    if len(text) <= min_length:
        prefix_length = min(2, show_prefix, len(text))
        if max_visible is not None:
            prefix_length = min(prefix_length, max_visible)
        return f"{text[:prefix_length]}{mask}"

    prefix_length = min(show_prefix, len(text))
    suffix_length = min(show_suffix, max(0, len(text) - prefix_length))
    if max_visible is not None:
        prefix_length = min(prefix_length, max_visible)
        suffix_length = min(suffix_length, max(0, max_visible - prefix_length))

    suffix = text[-suffix_length:] if suffix_length else ""
    return f"{text[:prefix_length]}{mask}{suffix}"


def escape_like_pattern(text: str, escape_char: str = "\\") -> str:
    """转义 SQL LIKE 查询中的特殊字符。

    LIKE 模式中 % 和 _ 是通配符，需要进行转义以实现精确匹配。

    Args:
        text: 需要转义的字符串
        escape_char: 转义字符，默认为反斜杠

    Returns:
        转义后的字符串

    Examples:
        >>> escape_like_pattern("test_1")
        'test\\_1'
        >>> escape_like_pattern("100%")
        '100\\%'
        >>> escape_like_pattern("path\\to\\file")
        'path\\\\to\\\\file'
    """
    if not text:
        return ""
    # 先转义转义字符本身，再转义 % 和 _
    return (
        text.replace(escape_char, escape_char * 2)
        .replace("%", f"{escape_char}%")
        .replace("_", f"{escape_char}_")
    )


# 按「字段: 值」逐行呈现的消息（如告警、通知）中，未转义的换行可让不可信输入
# 伪造字段行；把控制字符统一转义为可见形式后，信息保留但文本无法越行。
# \x85、\u2028、\u2029 不在 C0 控制区内，但 str.splitlines() 同样视作换行边界。
_CONTROL_CHAR_PATTERN = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029]")
_CONTROL_CHAR_ESCAPES = {"\t": "\\t", "\n": "\\n", "\r": "\\r"}


def _escape_control_char(match: re.Match[str]) -> str:
    char = match.group()
    escaped = _CONTROL_CHAR_ESCAPES.get(char)
    if escaped is not None:
        return escaped
    codepoint = ord(char)
    if codepoint > 0xFF:
        return f"\\u{codepoint:04x}"
    return f"\\x{codepoint:02x}"


def escape_control_chars(value: str) -> str:
    r"""把字符串中的控制字符转义为可见形式。

    面向按「字段: 值」逐行呈现的告警或单行日志字段：不可信文本中的换行会让
    调用方伪造字段行，转义后信息保留但无法越行。结果仅用于展示，不保证可逆
    （反斜杠本身不转义）。

    Args:
        value: 可能携带外部输入或异常内容的文本。

    Returns:
        控制字符转义后的文本；适合插入按行解析的告警或单行日志字段。

    Examples:
        >>> escape_control_chars("line1\nline2")
        'line1\\nline2'
    """
    return _CONTROL_CHAR_PATTERN.sub(_escape_control_char, value)
