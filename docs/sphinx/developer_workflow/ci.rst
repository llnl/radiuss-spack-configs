.. Copyright (c) 2026, Lawrence Livermore National Security, LLC and
.. other RADIUSS Project Developers. See the top-level COPYRIGHT file.
.. SPDX-License-Identifier: (MIT)

Use CI
======

A project's CI runs the developer workflow against its source checkout. RADIUSS
Spack Configs supplies shared ``SPEC`` jobs, the project supplies its build/test
command and custom jobs, and `RADIUSS Shared CI
<https://radiuss-shared-ci.readthedocs.io/en/latest/>`_ supplies versioned GitLab
components for machine execution, allocations, and reporting.

.. graphviz:: /figures/consumer-ci.dot
   :align: center
   :caption: Consumer CI combines shared specifications, project settings, and a selected CI component.
   :alt: Shared jobs and project settings feed pipeline composition. The selected Shared CI component revision provides execution. The generated child pipeline runs the project preparation, build, and test driver with SPEC.

**Legend:** dashed arrows supply inputs, dotted arrows select a revision,
and solid arrows show pipeline generation and execution.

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

Shared jobs set ``SPEC`` and extend the machine job template. For example,
the Dane GCC job uses ``PROJECT_DANE_VARIANTS`` and ``PROJECT_DANE_DEPS`` to
let each project add applicable variants and dependencies. Set these in the
project CI variables; do not impose a project-only option on all consumers.

When updating a project to the stack-based TOSS/Cray configuration, ensure every
custom or overridden job selects ``RADIUSS_SPACK_STACK``. Shared jobs already
set it; an inline compiler constraint in ``SPEC`` does not replace the stack.
See :ref:`select-build-stack` for available machines and stack selection.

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

.. _consumer-ci-reproducer:

Reproduce a CI failure
----------------------

Copy the block between ``### CI job ... reproducer`` and
``### End of reproducer`` in the job log. It checks out the recorded project
commit and submodules, exports the job variables, and invokes the project's
:ref:`build/test script <write-ci-script>`. Run it on the named machine,
adapting allocation options to the resources available to you.

For dependency preparation alone, follow :doc:`use_spack` with the reproducer's
stack and spec. See :doc:`how_to` for narrowing the failure to an Uberenv,
CMake, or CTest command.

When reporting a failure, include the project commit,
``git submodule status --recursive`` output, ``.uberenv_config.json``, machine,
expanded ``SPEC``, and failing command. This information identifies the
source, tools, and settings needed to reproduce the failure.
