"""共享日志写入器（丁维护）。

字段与事件见 docs/附录-共享契约.md 第 3 节。
甲、乙、丙通过本模块追加事件，不要各自手工拼 JSON 行。
"""


def append_event(run_dir, event, **fields):
    """向当前运行目录的一局 JSONL 追加一条事件。"""
    raise NotImplementedError(
        "丁：实现 append_event，并统一 schema_version、ts、episode、seed、step、actor 等字段"
    )
