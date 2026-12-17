from ultron.venom.frontier import SelfReflector
from ultron.venom.frontier.reflection import ReflectionLens


def test_empty_solution_fails_correctness():
    r = SelfReflector().reflect("objetivo qualquer", "   ")
    assert r.verdict[ReflectionLens.CORRECTNESS] is False
    assert r.overall_ok is False


def test_solution_with_todo_fails_correctness():
    r = SelfReflector().reflect("x", "código aqui TODO: completar")
    assert r.verdict[ReflectionLens.CORRECTNESS] is False


def test_solution_with_eval_flags_security():
    r = SelfReflector().reflect("executar entrada", "result = eval(user_input)\nassert result")
    assert r.verdict[ReflectionLens.SECURITY] is False


def test_solution_mentioning_tests_passes_verifiability():
    r = SelfReflector().reflect("x", "feito, com test_this cobrindo tudo")
    assert r.verdict[ReflectionLens.VERIFIABILITY] is True


def test_strong_solution_overall_ok():
    r = SelfReflector().reflect(
        "escrever função soma",
        "def soma(a, b): return a + b\nassert soma(1,2)==3  # test básico\n",
    )
    assert r.overall_ok is True
