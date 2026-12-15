#!/usr/bin/env python3
# Copyright (c) 2026, Lawrence Livermore National Security, LLC and
# RADIUSS project contributors. See the COPYRIGHT file for details.
#
# SPDX-License-Identifier: (MIT)

"""Audit a concrete stack environment: spack python check-stack-coherence.py.

Requirements on language/MPI virtuals are checked against every recorded edge,
including build dependencies. Externals without compiler edges have unknown
provenance and are counted separately. This is a selection check, not an ABI test.
Conditional machine GPU targets are checked on built GPU-enabled packages that
expose the corresponding variant, including packages with their own require.
Prebuilt externals retain their recorded target metadata; their language/MPI
bindings and the selected CUDA toolkit are still checked.
"""
import shlex

import spack.config
from spack.spec import Spec, parse_with_version_concrete
from spack.traverse import traverse_nodes

try:
    from spack.active_environment import active_environment
except ImportError:
    from spack.environment import active_environment


def main():
    environment = active_environment()
    if environment is None:
        raise SystemExit("Activate a concrete Spack environment first.")
    errors = []
    root_count = 0
    for group in environment.manifest.groups():
        roots = [spec for _, spec in environment.concretized_specs_by(group=group)]
        if not roots:
            continue
        root_count += len(roots)
        with environment.config_override_for_group(group=group):
            packages = spack.config.CONFIG.get("packages")
            providers = {}
            for virtual in ("c", "cxx", "fortran", "mpi"):
                requirements = packages.get(virtual, {}).get("require", [])
                if len(requirements) != 1 or not isinstance(requirements[0], str):
                    errors.append(f"{group}: expected one explicit {virtual} provider requirement")
                    continue
                providers[virtual] = Spec(requirements[0])
            # CUDA-enabled stacks must replace the shared catalog with one toolkit.
            cuda = packages.get("cuda", {})
            cuda_requirements = cuda.get("require", [])
            selected_cuda = None
            if cuda_requirements:
                if cuda.get("buildable") is not False:
                    errors.append(f"{group}: CUDA stack must use its selected external toolkit")
                if len(cuda_requirements) != 1 or not isinstance(cuda_requirements[0], str):
                    errors.append(f"{group}: expected one explicit CUDA version requirement")
                else:
                    selected_cuda = Spec("cuda " + cuda_requirements[0])
                    externals = cuda.get("externals", [])
                    if not selected_cuda.versions.concrete or len(externals) != 1:
                        errors.append(f"{group}: CUDA stack must expose one pinned toolkit external")
                    elif not parse_with_version_concrete(externals[0]["spec"]).satisfies(selected_cuda):
                        errors.append(f"{group}: CUDA external does not match {selected_cuda}")
            gpu_targets = {}
            for requirement in packages.get("all", {}).get("require", []):
                if not isinstance(requirement, dict) or "spec" not in requirement:
                    continue
                constraint = Spec(requirement["spec"])
                for feature, target in (("rocm", "amdgpu_target"), ("cuda", "cuda_arch")):
                    if requirement.get("when") == "+" + feature and target in constraint.variants:
                        gpu_targets[feature] = constraint
            bindings, target_checks, unknown = 0, 0, set()
            for node in traverse_nodes(roots):
                if not node.external:
                    for feature, target in (("rocm", "amdgpu_target"), ("cuda", "cuda_arch")):
                        if not node.satisfies(Spec("+" + feature)) or target not in node.variants:
                            continue
                        target_checks += 1
                        requirement = gpu_targets.get(feature)
                        if requirement is None:
                            errors.append(f"{group}: {node.name} needs a conditional {target} machine requirement")
                        elif not node.satisfies(requirement):
                            errors.append(f"{group}: {node.name} has {node.variants[target]}, expected {requirement}")
                if node.name == "cuda":
                    if selected_cuda is None:
                        errors.append(f"{group}: CUDA consumer requires a stack with one pinned toolkit")
                    elif not node.satisfies(selected_cuda):
                        errors.append(f"{group}: {node} violates CUDA requirement {selected_cuda}")
                recorded = False
                for edge in node.edges_to_dependencies():
                    for virtual in edge.virtuals:
                        if virtual not in providers:
                            continue
                        recorded = True
                        bindings += 1
                        if not edge.spec.satisfies(providers[virtual]):
                            errors.append(f"{group}: {node.name} uses {virtual}={edge.spec}, expected {providers[virtual]}")
                        # Pairing flags live on compiler metadata so package.require cannot erase them.
                        flag = {"c": "cflags", "cxx": "cxxflags", "fortran": "fflags"}.get(virtual)
                        if flag and not node.external:
                            externals = packages.get(edge.spec.name, {}).get("externals", [])
                            for external in externals:
                                if not edge.spec.satisfies(Spec(external["spec"])):
                                    continue
                                required_flags = external.get("extra_attributes", {}).get("flags", {}).get(flag, "")
                                actual = list(node.compiler_flags.get(flag, []))
                                if any(f not in actual for f in shlex.split(required_flags)):
                                    errors.append(f"{group}: {node.name} is missing compiler {flag}: {required_flags}")
                if node.external and not recorded:
                    unknown.add(node.name)
                if node.name.endswith("-runtime"):
                    for requirement in packages.get(node.name, {}).get("require", []):
                        if isinstance(requirement, str) and not node.satisfies(Spec(requirement)):
                            errors.append(f"{group}: {node} violates runtime requirement {requirement}")
            selected = ", ".join(f"{v}={s}" for v, s in providers.items())
            print(f"Stack {group}: {len(roots)} roots, {bindings} checked bindings; {selected}")
            print(f"  GPU targets: {target_checks} checked packages; "
                  + (", ".join(f"+{feature}: {target}" for feature, target in gpu_targets.items()) or "none"))
            print(f"  Externals without recorded language/MPI bindings: {', '.join(sorted(unknown)) or 'none'}")
    if not root_count:
        errors.append("No concrete roots found; concretize the environment before checking it.")
    if errors:
        raise SystemExit("Stack coherence check failed:\n" + "\n".join(errors))
    print("Stack coherence check passed.")


if __name__ == "__main__":
    main()
