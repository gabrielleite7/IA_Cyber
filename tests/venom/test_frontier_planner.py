from ultron.venom.frontier import PlanObjective, Planner, PlanSubtask
from ultron.venom.frontier.planner import PlanDocument


def test_skeleton_planner_creates_one_subtask_per_criterion():
    planner = Planner()
    obj = PlanObjective(text="x", success_criteria=("a", "b", "c"))
    doc = planner.build(obj)
    assert len(doc.subtasks) == 3
    assert doc.subtasks[0].depends_on == ()
    assert doc.subtasks[1].depends_on == (doc.subtasks[0].sid,)


def test_execution_order_topologically_sorts():
    doc = PlanDocument(
        objective=PlanObjective("x"),
        subtasks=[
            PlanSubtask(sid="c", title="c", depends_on=("a", "b")),
            PlanSubtask(sid="a", title="a"),
            PlanSubtask(sid="b", title="b", depends_on=("a",)),
        ],
    )
    order = [s.sid for s in doc.execution_order()]
    assert order.index("a") < order.index("b")
    assert order.index("b") < order.index("c")


def test_execution_order_falls_back_on_cycle():
    doc = PlanDocument(
        objective=PlanObjective("x"),
        subtasks=[
            PlanSubtask(sid="a", title="a", depends_on=("b",)),
            PlanSubtask(sid="b", title="b", depends_on=("a",)),
        ],
    )
    order = doc.execution_order()
    assert len(order) == 2


def test_custom_plan_fn_used_when_injected():
    def plan_fn(objective, hints):
        return PlanDocument(
            objective=objective,
            subtasks=[PlanSubtask(sid="only", title="só um passo")],
            risks=("teste",),
        )
    planner = Planner(plan_fn=plan_fn)
    doc = planner.build(PlanObjective("x"))
    assert doc.risks == ("teste",)
    assert len(doc.subtasks) == 1
