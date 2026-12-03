"""Pure Basilisk subsystem factories.

Each submodule builds one physical subsystem from its config slice and the
messages it reads, then returns a frozen assembly of Basilisk objects.
Scheduling, recorders, and the run loop stay in ``sim.py``.

This file imports nothing. Basilisk loads only when a submodule is imported
(``perovsat.models.spacecraft``, and the others), so ``import perovsat.models``
stays cheap and does not require a Basilisk install.
"""
