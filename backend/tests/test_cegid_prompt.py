import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "fine_tuned"))
from assistant import build_gemma_messages


def test_messages_fit_the_gemma_template():
    history = [{"role": "assistant", "content": "orphan"}, {"role": "user", "content": "a"},
               {"role": "user", "content": "b"}, {"role": "assistant", "content": "c"}]
    messages = build_gemma_messages("RULES", history, "question")
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[0]["content"].startswith("RULES")
    assert messages[-1]["content"] == "question"
    assert len(build_gemma_messages("RULES", None, "q")) == 1
