"""Readable provenance metadata for generated host configurations."""

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import logs
from .config import ProjectConfig, RepositoryConfig
from .errors import RadBatError
from .runner import capture_command


PREFIX = "# rad-bat provenance "
VERSION = 1
POLICIES = {"off", "warn", "error"}
COMPARISON_FIELDS = (
    "project_spec",
    "stack",
    "rsc_commit",
    "spack_url",
    "spack_commit",
    "environment",
    "sys_type",
    "repositories",
)


def _git_commit(path: Path) -> str:
    """Return the commit of the repository containing *path*, if available."""

    return capture_command(["git", "-C", str(path), "rev-parse", "HEAD"])


def _repository_record(
    config: ProjectConfig, repository: RepositoryConfig
) -> Dict[str, str]:
    if repository.path:
        path = Path(repository.path).expanduser()
        if not path.is_absolute():
            path = config.root / path
        resolved = path.resolve()
        record = {"path": repository.path}
        commit = _git_commit(resolved)
        if commit:
            record["commit"] = commit
        return record

    record = {
        "url": repository.url or "",
        "commit": repository.commit or "",
    }
    if repository.subdirectory:
        record["subdirectory"] = repository.subdirectory
    return record


def collect_provenance(
    config: ProjectConfig,
    project_spec: Optional[str],
    install_tree: Optional[Path] = None,
    environment: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Collect declarative and traceability inputs known without concretizing."""

    if config.spack is None:
        raise RadBatError("the project configuration has no spack section")
    values = os.environ if environment is None else environment
    stack = values.get("RAD_BAT_STACK")
    if stack is None:
        stack = values.get("RADIUSS_SPACK_STACK", "")

    rsc_root = Path(__file__).resolve().parents[1]
    result: Dict[str, Any] = {
        "version": VERSION,
        "project_spec": project_spec,
        "stack": stack,
        "rsc_commit": _git_commit(rsc_root),
        "spack_url": config.spack.url,
        "spack_commit": config.spack.commit,
        "environment": config.spack.environment,
        "sys_type": values.get("SYS_TYPE", ""),
        "repositories": [
            _repository_record(config, repository)
            for repository in config.spack.repositories
        ],
    }
    if install_tree is not None:
        result["install_tree"] = str(install_tree)
    for source, destination in (
        ("CI_COMMIT_SHA", "project_commit"),
        ("CI_PIPELINE_URL", "pipeline_url"),
        ("CI_JOB_URL", "job_url"),
        ("CI_JOB_NAME", "job_name"),
    ):
        value = values.get(source)
        if value:
            result[destination] = value
    return result


def write_provenance(path: Path, provenance: Dict[str, Any]) -> None:
    """Prepend readable, independently parseable provenance fields to *path*."""

    lines = [
        "#------------------------------------------------------------------------------",
        "# rad-bat host-config provenance",
    ]
    for name, value in provenance.items():
        lines.append(
            "{}{}: {}".format(
                PREFIX,
                name,
                json.dumps(value, sort_keys=True, separators=(",", ":")),
            )
        )
    lines.extend(
        [
            "#------------------------------------------------------------------------------",
            "",
        ]
    )
    try:
        original = path.read_text(encoding="utf-8")
        path.write_text("\n".join(lines) + original, encoding="utf-8")
    except OSError as error:
        raise RadBatError("cannot write provenance to {}: {}".format(path, error))


def read_provenance(path: Path) -> Dict[str, Any]:
    """Read the rad-bat provenance header from *path*."""

    result: Dict[str, Any] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        raise RadBatError("cannot read provenance from {}: {}".format(path, error))
    for line in lines:
        if not line.startswith(PREFIX):
            continue
        field = line[len(PREFIX) :]
        name, separator, encoded = field.partition(": ")
        if not separator or not name:
            raise RadBatError("invalid rad-bat provenance line in {}: {}".format(path, line))
        try:
            result[name] = json.loads(encoded)
        except ValueError:
            raise RadBatError("invalid rad-bat provenance value for {} in {}".format(name, path))
    return result


def check_provenance(
    path: Path,
    current: Dict[str, Any],
    policy: str,
) -> None:
    """Apply *policy* to differences between recorded and current inputs."""

    if policy not in POLICIES:
        raise RadBatError("provenance policy must be off, warn, or error")
    if policy == "off":
        return

    recorded = read_provenance(path)
    differences: List[str] = []
    if not recorded:
        differences.append("host-config has no rad-bat provenance header")
    else:
        if recorded.get("version") != VERSION:
            differences.append(
                "provenance version differs: recorded {!r}, current {!r}".format(
                    recorded.get("version"), VERSION
                )
            )
        for field in COMPARISON_FIELDS:
            expected = current.get(field)
            actual = recorded.get(field)
            if actual != expected:
                differences.append(
                    "{} differs: recorded {!r}, current {!r}".format(
                        field, actual, expected
                    )
                )

    if not differences:
        logs.info("Host-config provenance matches current declarative inputs.")
        return
    for difference in differences:
        logs.warning("Host-config provenance: {}".format(difference))
    if policy == "error":
        raise RadBatError(
            "host-config provenance differs from current declarative inputs"
        )
