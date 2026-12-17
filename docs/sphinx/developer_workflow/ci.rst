.. Copyright (c) 2026, Lawrence Livermore National Security, LLC and
.. other RADIUSS Project Developers. See the top-level COPYRIGHT file.
.. SPDX-License-Identifier: (MIT)

Use CI
======

A project's CI runs the developer workflow against its source checkout. RADIUSS
Spack Configs supplies shared specification jobs, the project supplies its
build/test command and custom jobs, and `RADIUSS Shared CI
<https://radiuss-shared-ci.readthedocs.io/en/latest/>`_ supplies versioned GitLab
components for machine execution, allocations, and reporting.

.. graphviz:: /figures/consumer-ci.dot
   :align: center
   :caption: Consumer CI combines shared specifications, project settings, and a selected CI component.
   :alt: Shared jobs and project settings feed pipeline composition. The selected Shared CI component revision provides execution. The generated child pipeline runs the project preparation, build, and test driver with the selected spec.

RADIUSS Spack Configs also has its own CI to :doc:`validate Spack environments
<../ci_implementation/index>`.

.. _consumer-shared-jobs:

Compose shared and project jobs
-------------------------------

In the RAJA integration, a generation job combines
``scripts/radiuss-spack-configs/gitlab/radiuss-jobs/dane.yml`` and
``.gitlab/jobs/dane.yml`` into a ``dane-jobs.yml`` artifact. The child pipeline
includes the selected Shared CI machine component, project custom jobs, and
that artifact. RAJA passes its build/test script through the component's
``job_cmd`` input, commonly from ``JOB_CMD``.

Follow the integration instructions for the selected Shared CI component
version, including its required stages and inputs. Older ``project/ref/file``
template examples are not interchangeable with the component interface.

When rad-bat CI jobs provide a stack or spec, whether shared or project-local,
they use ``RAD_BAT_STACK`` and ``RAD_BAT_SPEC``. A job may instead define only
``RAD_BAT_HOST_CONFIG_NAME`` when the project maintains that host-config
independently.

.. note::

   ``RADIUSS_SPACK_STACK`` and ``RADIUSS_SPACK_SPEC`` are the native spellings
   for direct RSC use. Rad-bat also accepts them to make it easy to move between
   the two interfaces.

Shared RSC jobs compose ``RAD_BAT_SPEC`` from project-provided fragments. For
example, the Dane GCC job uses ``PROJECT_DANE_VARIANTS`` and
``PROJECT_DANE_DEPS`` so each consuming project can add applicable variants and
dependencies. Set these fragments in the project CI variables; do not impose a
project-only option on all consumers of a shared job.

When updating a project to the stack-based TOSS/Cray configuration, ensure every
custom or overridden job refreshed through Spack selects ``RAD_BAT_STACK``.
Shared jobs use the same interface. An inline compiler constraint in
``RAD_BAT_SPEC`` does not replace the stack. See
:ref:`select-build-stack` for available machines and stack selection.

Overrides and merged configuration
----------------------------------

Keep shared definitions before project definitions when composing jobs, so the
project's overrides take precedence in the supported integration. Because a
combined artifact can contain repeated YAML keys, inspect GitLab's final
merged configuration; do not assume every YAML parser merges duplicate job
mappings field by field. Preserve the required shared fields in a local
replacement unless the integration explicitly merges them.

A local job with the same name can adjust its spec, resources, or
``allow_failure`` behavior. A new name adds a separate job. Review overrides
whenever updating the RADIUSS Spack Configs submodule: a renamed or changed shared
job may invalidate the override. Temporary ``allow_failure: true`` exceptions
should have a tracked cause and a removal condition.

Use maintained host configurations with rad-bat
------------------------------------------------

A project using :doc:`rad_bat` can keep one job definition for both ordinary
CI and dependency refresh. Each maintained job stores its spec beside a stable
``RAD_BAT_HOST_CONFIG_NAME``. With ``RAD_BAT_MODE`` unset, the inputs select
the workflow:

.. list-table:: Environment-driven mode selection
   :header-rows: 1
   :widths: 25 30 45

   * - ``RAD_BAT_SPEC`` or ``RADIUSS_SPACK_SPEC``
     - Host-config selector
     - Selected mode
   * - Set
     - Unset
     - Spack
   * - Unset
     - Set
     - Host-config
   * - Set
     - Set
     - Host-config
   * - Unset
     - Unset
     - Error

A selector is a direct ``RAD_BAT_HOST_CONFIG`` or legacy ``HOST_CONFIG``, or a
``RAD_BAT_HOST_CONFIG_NAME`` resolved below ``RAD_BAT_HOST_CONFIG_DIR``. Empty
values count as unset. An explicit ``RAD_BAT_MODE=host-config`` or
``RAD_BAT_MODE=spack`` overrides inference but still requires that mode's
inputs. Each job logs which inputs are set and the selected mode without
printing their values.

This convention gives maintained jobs a fast ordinary path while preserving
Spack behavior for a new ``RAD_BAT_SPEC``-only job. A missing selected host
configuration is an error and never triggers Spack implicitly.

Refresh maintained host configurations
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Start a pipeline explicitly with ``RAD_BAT_MODE=spack`` to refresh the full
maintained set. The existing jobs concretize their specs, install dependencies
into a project-owned immutable generation, and publish generated host
configurations as GitLab artifacts. Download and review the artifacts, then
commit them to the project's ``host-configs/`` directory through the normal
GitHub pull-request workflow. The GitLab mirror is not modified by the
pipeline, and generated files never overwrite tracked files automatically.

``rad-bat`` does not infer staleness or compute a concrete-DAG fingerprint.
It records readable declarative provenance in generated host-configs and can
compare it in host-config mode with an ``off``, ``warn``, or ``error`` policy.
This comparison does not invoke Spack and remains incomplete for moving
references and external state. Developers therefore remain responsible for
requesting refreshes; intentionally dynamic jobs should select Spack mode
explicitly. Buildcache publication is also explicit through
``RAD_BAT_PUSH_TO_BUILDCACHE``.

Connect rad-bat to Shared CI
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Pass ``scripts/radiuss-spack-configs/bin/rad-bat`` as the machine component's
opaque ``job_cmd``. When executing from the submodule, set ``PYTHONPATH`` to
the submodule root because Flux may copy the launcher into its spool directory
while the separate ``rad_bat`` package remains in the project checkout.

The Shared CI machine component initializes and loads ``MODULE_LIST`` before
launching its Slurm or Flux command, and the reproducer must do the same.
Project CI retains ownership of resource flags, specs, storage paths, and the
project driver. See :doc:`../maintainer_guide/rad_bat` for this boundary and
scheduler descriptor handling.

.. _consumer-ci-reproducer:

Reproduce a CI failure
----------------------

Copy the block between ``### CI job ... reproducer`` and
``### End of reproducer`` in the job log. It checks out the recorded project
commit and submodules, exports the job variables, and invokes the project's
:ref:`build/test script <write-ci-script>`. Run it on the named machine,
adapting allocation options to the resources available to you.

For dependency preparation alone, run :doc:`rad_bat` in Spack mode with the
reproducer's stack selection and expanded spec. See :doc:`how_to` for narrowing
the failure to a rad-bat, Spack, CMake, or CTest command.

When reporting a failure, include the project commit,
``git submodule status --recursive`` output, ``.rad-bat.json``, machine,
selected mode, expanded rad-bat spec, host-config name,
and failing command. This information identifies the
source, tools, and settings needed to reproduce the failure. In a compute allocation, run the
:ref:`project build/test script <write-ci-script>` or the failing rad-bat,
Spack, CMake, or CTest command. See :doc:`how_to` for narrowing the failure.
