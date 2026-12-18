"""Bridge between ``venom.models.ModelRouter`` and the CODE planner/engineer.

Produces:

  * an ``interpreter`` callable for ``ProjectPlanner`` that asks the
    model to emit a JSON plan, then parses it into ``PlanStep`` objects
  * a ``content_writer`` callable for ``CodeEngineer`` that asks the
    model to produce a file's contents for a scaffold/edit step

Both callables fall back to deterministic stdlib behaviour when the
model response cannot be parsed, so the orchestrator never stalls.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence

from .planner import PlanStep, StepKind, default_interpreter
from .project_context import ProjectFingerprint
from ..models.provider import ModelRequest, ModelResponse, ModelTier
from ..models.router import ModelRouter


_JSON_FENCE = re.compile(r"```(?:json)?\s*(.+?)```", re.DOTALL)


def _extract_json(text: str) -> Optional[object]:
    """Pull a JSON object from a model response, tolerating code fences."""
    m = _JSON_FENCE.search(text)
    chunk = m.group(1).strip() if m else text.strip()
    try:
        return json.loads(chunk)
    except json.JSONDecodeError:
        # try to locate a top-level {...}
        start = chunk.find("{")
        end = chunk.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(chunk[start : end + 1])
            except json.JSONDecodeError:
                return None
        return None


def build_model_interpreter(router: ModelRouter) -> Callable[[str, ProjectFingerprint], List[PlanStep]]:
    """Return a planner interpreter that uses the model router."""
    system = (
        "Voce é o Project Planner do VENOM CODE. "
        "Receba uma solicitação em pt-BR e devolva APENAS um JSON com a lista 'steps'. "
        "Cada step tem: title (str), kind (um de inspect/scaffold/edit/install/run/test/debug/git/refactor/document), "
        "tool (str), params (dict opcional), depends_on (lista de titulos opcional), "
        "optional (bool opcional), rationale (str). "
        "Não invente ferramentas; use apenas as registradas pelo engenheiro."
    )

    def interpret(request: str, fp: ProjectFingerprint) -> List[PlanStep]:
        prompt_body = json.dumps({
            "request": request,
            "fingerprint": fp.to_dict(),
        }, ensure_ascii=False)
        req = ModelRequest(
            system=system,
            messages=({"role": "user", "content": prompt_body},),
            max_tokens=1024,
            temperature=0.0,
            json_mode=True,
        )
        try:
            response, _ = router.complete(req)
        except Exception:
            return default_interpreter(request, fp)

        payload = _extract_json(response.text)
        if not isinstance(payload, dict) or not isinstance(payload.get("steps"), list):
            return default_interpreter(request, fp)

        steps: List[PlanStep] = []
        title_to_id: dict[str, str] = {}
        for idx, raw in enumerate(payload["steps"], start=1):
            if not isinstance(raw, dict):
                continue
            title = str(raw.get("title") or f"step {idx}")[:200]
            kind_raw = str(raw.get("kind", "inspect"))
            try:
                kind = StepKind(kind_raw)
            except ValueError:
                kind = StepKind.INSPECT
            tool = str(raw.get("tool") or "")
            if not tool:
                continue
            params = raw.get("params") or {}
            if not isinstance(params, dict):
                params = {}
            deps_raw = raw.get("depends_on") or []
            if not isinstance(deps_raw, list):
                deps_raw = []
            sid = f"s{idx:03d}"
            title_to_id[title] = sid
            depends_on = tuple(title_to_id.get(str(d), "") for d in deps_raw if title_to_id.get(str(d)))
            steps.append(PlanStep(
                step_id=sid,
                kind=kind,
                title=title,
                tool=tool,
                params=params,
                depends_on=depends_on,
                optional=bool(raw.get("optional", False)),
                rationale=str(raw.get("rationale", "")[:280]),
            ))
        if not steps:
            return default_interpreter(request, fp)
        return steps

    return interpret


def build_content_writer(router: ModelRouter) -> Callable[[PlanStep], str]:
    """Return a ContentWriter that produces file contents via the model."""
    system = (
        "Voce é o Code Engineer do VENOM CODE. "
        "Dado um step com title/rationale/params, produza APENAS o conteúdo do arquivo pedido, "
        "sem explicações, sem code fences, pronto para gravação. Preserve estilo do projeto quando houver."
    )

    def writer(step: PlanStep) -> str:
        prompt_body = json.dumps({
            "title": step.title,
            "kind": step.kind.value,
            "params": step.params,
            "rationale": step.rationale,
        }, ensure_ascii=False)
        req = ModelRequest(
            system=system,
            messages=({"role": "user", "content": prompt_body},),
            max_tokens=4096,
            temperature=0.1,
        )
        try:
            response, _ = router.complete(req)
            text = response.text
        except Exception as exc:
            raise RuntimeError(f"content writer failed: {exc!r}") from exc

        # strip accidental code fences
        m = _JSON_FENCE.search(text)
        if m is not None:
            # a generic fence, not necessarily json
            fence_re = re.compile(r"```[a-zA-Z]*\s*(.+?)```", re.DOTALL)
            fm = fence_re.search(text)
            if fm is not None:
                return fm.group(1).rstrip() + "\n"
        return text

    return writer
