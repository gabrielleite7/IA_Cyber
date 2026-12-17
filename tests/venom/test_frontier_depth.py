from ultron.venom.frontier import DepthSelector, ReasoningDepth


def test_critical_marker_promotes_to_critical():
    sel = DepthSelector()
    assert sel.classify("", "fazer deploy em produção") is ReasoningDepth.CRITICAL
    assert sel.classify("", "exploit do CVE-2024-1234") is ReasoningDepth.CRITICAL


def test_deep_for_investigation():
    sel = DepthSelector()
    assert sel.classify("", "investigar a arquitetura do serviço X") is ReasoningDepth.DEEP


def test_shallow_for_short_lookup():
    sel = DepthSelector()
    assert sel.classify("", "qual é a versão atual?") is ReasoningDepth.SHALLOW


def test_standard_default():
    sel = DepthSelector()
    assert sel.classify("", "gere uma função python simples") is ReasoningDepth.STANDARD


def test_long_prompt_promotes_to_deep():
    sel = DepthSelector(long_prompt_chars=50)
    text = "x " * 60
    assert sel.classify("", text) is ReasoningDepth.DEEP
