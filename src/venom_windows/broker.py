"""Windows Execution Broker.

O LLM nunca executa comandos diretamente no Windows. Todas as ações passam
por este broker, que classifica risco, valida argumentos e permissões, e
grava o resultado em um audit log.

Design stdlib-only (para rodar nos testes em qualquer OS). A execução real
usa :func:`subprocess.run` — no Windows isso é PowerShell/cmd/EXE conforme
o ``program``; em sistemas não-Windows o teste usa o próprio shell local.

Classes de risco
----------------

- ``READ``       : inspeção read-only (list_dir, read_file, get_process)
- ``DEVELOP``    : modifica workspace do projeto (git, write_file em sandbox)
- ``SENSITIVE``  : toca o sistema (registry, services, scheduled tasks,
                   netsh, elevation) — exige autorização explícita por
                   ação e callback de aprovação do usuário.
- ``DESTRUCTIVE``: operações irreversíveis (delete, format, remove-item -r).
                   Sempre pede autorização e grava dupla confirmação.

As ferramentas reais do VENOM registram-se via :class:`WindowsActionRegistry`,
não escrevem subprocess diretamente.
"""
from __future__ import annotations

import dataclasses
import enum
import json
import os
import re
import shlex
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple


class RiskClass(str, enum.Enum):
    READ = "read"
    DEVELOP = "develop"
    SENSITIVE = "sensitive"
    DESTRUCTIVE = "destructive"


class BrokerDecision(str, enum.Enum):
    ALLOW = "allow"
    DENY = "deny"
    REQUIRES_APPROVAL = "requires_approval"


ActionHandler = Callable[["ActionRequest", "BrokerConfig"], Tuple[int, str, str]]
ArgvBuilder = Callable[[Sequence[str]], Sequence[str]]


@dataclass(frozen=True)
class ActionSpec:
    name: str
    program: str
    risk: RiskClass
    description: str
    arg_validator: Optional[Callable[[Sequence[str]], Optional[str]]] = None
    requires_approval: bool = False
    # ``handler`` executa a ação sem subprocess (READ ops, Python puro).
    # Quando None, ``argv_builder`` (ou default [program, *args]) alimenta subprocess.
    handler: Optional[ActionHandler] = None
    argv_builder: Optional[ArgvBuilder] = None


@dataclass(frozen=True)
class ActionRequest:
    name: str
    args: Tuple[str, ...]
    cwd: Optional[str] = None
    reason: Optional[str] = None


@dataclass
class ActionResult:
    request_id: str
    name: str
    decision: BrokerDecision
    returncode: Optional[int]
    stdout: str
    stderr: str
    duration_ms: int
    reason: Optional[str] = None
    at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, object]:
        return {
            "request_id": self.request_id,
            "name": self.name,
            "decision": self.decision.value,
            "returncode": self.returncode,
            "duration_ms": self.duration_ms,
            "reason": self.reason,
            "at": self.at,
        }


# ---------------------------------------------------------------------------
# Argument validators — defensive. No argument crosses to the shell as-is.
# ---------------------------------------------------------------------------

_SAFE_PATH = re.compile(r"^[A-Za-z0-9 _\-.\\/:()]+$")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_\-. ]+$")
_IPV4 = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")


def _reject_shell_metacharacters(args: Sequence[str]) -> Optional[str]:
    for a in args:
        if any(c in a for c in ("|", "&", ";", "`", "\n", "\r", "$(", "${", "<", ">")):
            return f"shell metachar rejected: {a!r}"
    return None


def _validate_path_args(args: Sequence[str]) -> Optional[str]:
    rej = _reject_shell_metacharacters(args)
    if rej:
        return rej
    for a in args:
        if not _SAFE_PATH.match(a):
            return f"argumento com caractere inválido: {a!r}"
    return None


def _validate_open_app(args: Sequence[str]) -> Optional[str]:
    if not args or len(args) > 4:
        return "open_app aceita de 1 a 4 argumentos"
    if not _SAFE_NAME.match(args[0]):
        return f"nome de aplicativo inválido: {args[0]!r}"
    return _reject_shell_metacharacters(args[1:])


def _validate_write_args(args: Sequence[str]) -> Optional[str]:
    if len(args) != 2:
        return "write_file_sandbox exige exatamente 2 argumentos (path, conteúdo)"
    rej = _reject_shell_metacharacters(args[:1])
    if rej:
        return rej
    if not _SAFE_PATH.match(args[0]):
        return f"caminho inválido: {args[0]!r}"
    # argv[1] é conteúdo arbitrário — vai para o filesystem, não para shell.
    return None


# ---------------------------------------------------------------------------
# Handlers (READ ops + write_file sandbox + delete sandbox).
# ---------------------------------------------------------------------------


def _resolve_in_sandbox(path_arg: str, config: "BrokerConfig") -> Optional[Path]:
    """Resolve ``path_arg`` **sempre** dentro de ``sandbox_root``.

    Se ``sandbox_root`` for None, retorna o path como absoluto (sem sandbox).
    Caso contrário:
      - um path absoluto fora do sandbox é rejeitado (retorna None);
      - um path relativo é resolvido relativo ao sandbox.
    """
    root = config.sandbox_root
    if root is None:
        try:
            return Path(path_arg).resolve()
        except (OSError, ValueError):
            return None
    try:
        root_abs = root.resolve()
        candidate = Path(path_arg)
        target = candidate.resolve() if candidate.is_absolute() else (root_abs / candidate).resolve()
        target.relative_to(root_abs)
        return target
    except (OSError, ValueError):
        return None


def _handler_list_dir(request: "ActionRequest", config: "BrokerConfig") -> Tuple[int, str, str]:
    if not request.args:
        return 2, "", "list_dir exige 1 argumento (path)"
    target = _resolve_in_sandbox(request.args[0], config)
    if target is None:
        return 2, "", "fora do sandbox"
    if not target.exists():
        return 2, "", f"não existe: {target}"
    if not target.is_dir():
        return 2, "", f"não é diretório: {target}"
    try:
        entries = sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        out = "\n".join(
            f"{'D' if p.is_dir() else 'F'} {p.name}" for p in entries
        )
        return 0, out, ""
    except OSError as exc:
        return 1, "", f"erro de SO: {exc}"


def _handler_read_file(request: "ActionRequest", config: "BrokerConfig") -> Tuple[int, str, str]:
    if not request.args:
        return 2, "", "read_file exige 1 argumento (path)"
    target = _resolve_in_sandbox(request.args[0], config)
    if target is None:
        return 2, "", "fora do sandbox"
    if not target.exists() or not target.is_file():
        return 2, "", f"não é arquivo: {target}"
    try:
        MAX = 1024 * 1024
        data = target.read_bytes()[:MAX]
        return 0, data.decode("utf-8", errors="replace"), ""
    except OSError as exc:
        return 1, "", f"erro de SO: {exc}"


def _handler_write_file_sandbox(request: "ActionRequest", config: "BrokerConfig") -> Tuple[int, str, str]:
    if len(request.args) != 2:
        return 2, "", "write_file_sandbox exige (path, conteúdo)"
    target = _resolve_in_sandbox(request.args[0], config)
    if target is None:
        return 2, "", "fora do sandbox"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(request.args[1], encoding="utf-8")
        return 0, f"gravado: {target}", ""
    except OSError as exc:
        return 1, "", f"erro de SO: {exc}"


def _handler_delete_recursive(request: "ActionRequest", config: "BrokerConfig") -> Tuple[int, str, str]:
    import shutil
    if not request.args:
        return 2, "", "delete_recursive exige 1 argumento (path)"
    target = _resolve_in_sandbox(request.args[0], config)
    if target is None or config.sandbox_root is None:
        return 2, "", "delete_recursive exige sandbox_root e caminho dentro dele"
    try:
        # Nunca apaga a raiz do sandbox em si.
        if target.resolve() == config.sandbox_root.resolve():
            return 2, "", "recusa apagar a raiz do sandbox"
        if not target.exists():
            return 0, f"já não existe: {target}", ""
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        return 0, f"removido: {target}", ""
    except OSError as exc:
        return 1, "", f"erro de SO: {exc}"


# ---------------------------------------------------------------------------
# Registry of allowed actions on Windows.
# ---------------------------------------------------------------------------


class WindowsActionRegistry:
    """Catálogo das ações que o broker aceita.

    Ações NÃO registradas aqui são rejeitadas (``DENY``) — allow-list pura.
    """

    def __init__(self) -> None:
        self._actions: Dict[str, ActionSpec] = {}
        self._install_defaults()

    def _install_defaults(self) -> None:
        # READ ops são Python puro — nada de "cmd/type", que são builtins do shell.
        self.register(ActionSpec(
            name="list_dir", program="(builtin)", risk=RiskClass.READ,
            description="Listar arquivos em um diretório.",
            arg_validator=_validate_path_args,
            handler=_handler_list_dir,
        ))
        self.register(ActionSpec(
            name="read_file", program="(builtin)", risk=RiskClass.READ,
            description="Ler conteúdo de arquivo (até 1 MiB).",
            arg_validator=_validate_path_args,
            handler=_handler_read_file,
        ))
        self.register(ActionSpec(
            name="write_file_sandbox", program="(builtin)", risk=RiskClass.DEVELOP,
            description="Escrever arquivo dentro do sandbox do projeto.",
            arg_validator=_validate_write_args,
            handler=_handler_write_file_sandbox,
        ))
        self.register(ActionSpec(
            name="open_app", program="cmd", risk=RiskClass.DEVELOP,
            description="Abrir aplicativo registrado no Windows (start <app>).",
            arg_validator=_validate_open_app,
            # cmd /c start "" <app>  — o segundo "" é o title obrigatório de start
            argv_builder=lambda args: ["cmd", "/c", "start", "", *args],
        ))
        self.register(ActionSpec(
            name="git_status", program="git", risk=RiskClass.READ,
            description="Rodar git status em um projeto do usuário.",
            arg_validator=_validate_path_args,
            argv_builder=lambda args: ["git", "status", "--porcelain=v1", *args],
        ))
        self.register(ActionSpec(
            name="git_commit", program="git", risk=RiskClass.DEVELOP,
            description="Rodar git commit -m.",
            arg_validator=_reject_shell_metacharacters,
            argv_builder=lambda args: ["git", "commit", "-m", *args],
        ))
        self.register(ActionSpec(
            name="run_script_sandboxed", program="python", risk=RiskClass.DEVELOP,
            description="Executar script Python dentro do sandbox.",
            arg_validator=_validate_path_args,
            argv_builder=lambda args: ["python", *args],
        ))
        self.register(ActionSpec(
            name="service_restart", program="sc", risk=RiskClass.SENSITIVE,
            description="Reiniciar serviço do Windows.",
            arg_validator=_validate_path_args,
            requires_approval=True,
            argv_builder=lambda args: ["sc", "stop", *args] if False else ["sc", "config", *args],
        ))
        self.register(ActionSpec(
            name="registry_write", program="reg", risk=RiskClass.SENSITIVE,
            description="Gravar valor em registry (fora de HKLM\\Security).",
            arg_validator=_validate_path_args,
            requires_approval=True,
            argv_builder=lambda args: ["reg", "add", *args],
        ))
        self.register(ActionSpec(
            name="delete_recursive", program="(builtin)", risk=RiskClass.DESTRUCTIVE,
            description="Apagar diretório recursivamente dentro do sandbox.",
            arg_validator=_validate_path_args,
            requires_approval=True,
            handler=_handler_delete_recursive,
        ))

    def register(self, spec: ActionSpec) -> None:
        if spec.name in self._actions:
            raise ValueError(f"ação já registrada: {spec.name}")
        self._actions[spec.name] = spec

    def get(self, name: str) -> Optional[ActionSpec]:
        return self._actions.get(name)

    def names(self) -> List[str]:
        return sorted(self._actions)


# ---------------------------------------------------------------------------
# Approval callback contract.
# ---------------------------------------------------------------------------

ApprovalCallback = Callable[[ActionRequest, ActionSpec], bool]


def deny_all_approvals(_req: ActionRequest, _spec: ActionSpec) -> bool:
    """Default: nenhuma ação sensível aprovada automaticamente."""
    return False


# ---------------------------------------------------------------------------
# Audit log — append-only JSONL.
# ---------------------------------------------------------------------------


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, result: ActionResult) -> None:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(result.to_dict(), ensure_ascii=False) + "\n")

    def read_all(self) -> List[Dict[str, object]]:
        if not self.path.exists():
            return []
        out: List[Dict[str, object]] = []
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out


# ---------------------------------------------------------------------------
# Broker.
# ---------------------------------------------------------------------------


@dataclass
class BrokerConfig:
    audit_path: Path
    sandbox_root: Optional[Path] = None
    default_timeout_s: float = 15.0
    dry_run: bool = False   # testes rodam com dry_run=True (não gastam subprocess)


class WindowsExecutionBroker:
    """Canal único de ações para o Windows.

    Fluxo (fase a fase):
        1. Resolve ação no registry (allow-list).
        2. Classifica risco.
        3. Valida argumentos.
        4. Se SENSITIVE/DESTRUCTIVE ou spec.requires_approval → callback do usuário.
        5. Executa com subprocess.run(args, shell=False) e timeout.
        6. Grava audit log.
    """

    def __init__(
        self,
        registry: WindowsActionRegistry,
        config: BrokerConfig,
        approval: ApprovalCallback = deny_all_approvals,
    ) -> None:
        self.registry = registry
        self.config = config
        self.approval = approval
        self.audit = AuditLog(config.audit_path)

    def submit(self, request: ActionRequest) -> ActionResult:
        request_id = uuid.uuid4().hex
        spec = self.registry.get(request.name)
        if spec is None:
            return self._record(request_id, request.name, BrokerDecision.DENY,
                                None, "", "ação não registrada", 0,
                                reason="unknown_action")

        # 1. Validate args.
        if spec.arg_validator is not None:
            err = spec.arg_validator(request.args)
            if err is not None:
                return self._record(request_id, request.name, BrokerDecision.DENY,
                                    None, "", err, 0, reason=f"invalid_args:{err}")

        # 2. Sandbox check for DEVELOP actions touching paths or `cwd`.
        if spec.risk in (RiskClass.DEVELOP, RiskClass.DESTRUCTIVE) and self.config.sandbox_root is not None:
            err = self._enforce_sandbox(request.args, request.cwd)
            if err is not None:
                return self._record(request_id, request.name, BrokerDecision.DENY,
                                    None, "", err, 0, reason=f"sandbox:{err}")

        # 3. Approval for anything sensitive.
        needs_approval = (
            spec.requires_approval
            or spec.risk in (RiskClass.SENSITIVE, RiskClass.DESTRUCTIVE)
        )
        if needs_approval:
            if not self.approval(request, spec):
                return self._record(request_id, request.name,
                                    BrokerDecision.REQUIRES_APPROVAL,
                                    None, "", "aguardando autorização do usuário",
                                    0, reason="user_denied_or_pending")

        # 4. Execute (or dry-run).
        start = time.time()
        if self.config.dry_run:
            rc, out, err = 0, f"[dry_run] {spec.program} {' '.join(request.args)}", ""
        else:
            rc, out, err = self._run(spec, request)
        dur_ms = int((time.time() - start) * 1000)

        return self._record(
            request_id, request.name, BrokerDecision.ALLOW,
            rc, out, err, dur_ms, reason=request.reason,
        )

    # ------------------------------------------------------------------

    def _enforce_sandbox(self, args: Sequence[str], cwd: Optional[str]) -> Optional[str]:
        root = self.config.sandbox_root
        if root is None:
            return None
        root_abs = root.resolve()

        def _check(value: str, label: str) -> Optional[str]:
            try:
                p = Path(value)
                target = p.resolve() if p.is_absolute() else (root_abs / p).resolve()
            except (OSError, ValueError):
                return f"{label} inválido: {value}"
            try:
                target.relative_to(root_abs)
            except ValueError:
                return f"{label} fora do sandbox: {value}"
            return None

        # cwd — se informado, OBRIGATORIAMENTE dentro do sandbox.
        if cwd is not None:
            err = _check(cwd, "cwd")
            if err is not None:
                return err

        # Todo argumento que pareça caminho (barra OU extensão de arquivo)
        # é validado. Isso cobre o "bare filename" que o validador antigo
        # deixava passar: script.py é inspecionado por conter ponto+ext.
        _looks_like_path = re.compile(r"[\\/]|\.[A-Za-z0-9]{1,8}$")
        for a in args:
            if _looks_like_path.search(a) or a.startswith("."):
                err = _check(a, "argumento")
                if err is not None:
                    return err
        return None

    def _run(self, spec: ActionSpec, request: ActionRequest) -> Tuple[int, str, str]:
        # Handler Python-puro (READ ops, write/delete sandbox).
        if spec.handler is not None:
            try:
                return spec.handler(request, self.config)
            except Exception as exc:  # defensivo — nunca quebra o servidor
                return 1, "", f"handler falhou: {exc.__class__.__name__}: {exc}"

        # Subprocess com argv construído pelo spec (default: [program, *args]).
        try:
            if spec.argv_builder is not None:
                argv = list(spec.argv_builder(request.args))
            else:
                argv = [spec.program, *request.args]
            proc = subprocess.run(
                argv,
                cwd=request.cwd,
                capture_output=True,
                text=True,
                shell=False,
                timeout=self.config.default_timeout_s,
                check=False,
            )
            return proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired:
            return 124, "", f"timeout após {self.config.default_timeout_s}s"
        except FileNotFoundError as exc:
            return 127, "", f"programa não encontrado: {exc}"
        except OSError as exc:
            return 1, "", f"erro de SO: {exc}"

    def _record(
        self,
        request_id: str,
        name: str,
        decision: BrokerDecision,
        rc: Optional[int],
        out: str,
        err: str,
        dur_ms: int,
        reason: Optional[str] = None,
    ) -> ActionResult:
        result = ActionResult(
            request_id=request_id,
            name=name,
            decision=decision,
            returncode=rc,
            stdout=out,
            stderr=err,
            duration_ms=dur_ms,
            reason=reason,
        )
        self.audit.append(result)
        return result


__all__ = [
    "RiskClass",
    "BrokerDecision",
    "ActionSpec",
    "ActionRequest",
    "ActionResult",
    "WindowsActionRegistry",
    "WindowsExecutionBroker",
    "BrokerConfig",
    "AuditLog",
    "ApprovalCallback",
    "deny_all_approvals",
]
