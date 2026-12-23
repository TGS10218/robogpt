"""The safe-stop sequence's managed worker in `main_ros` is the in-process
pick-and-place run, not the `vision` container (09-10).

These tests drive `PickAndPlaceTaskSupervisor` the way `RuntimeLifecycle` does:
from a worker thread (`asyncio.to_thread`) while the run's loop keeps spinning.
"""

import asyncio

from rokey_p2.api.pick_and_place_http import PickAndPlaceBinding, PickAndPlaceTaskSupervisor
from rokey_p2.api.scan_3d_map_http import Scan3dMapBinding


def _track(binding: PickAndPlaceBinding, coro) -> asyncio.Task[None]:
    binding.loop = asyncio.get_running_loop()
    task = asyncio.create_task(coro)
    binding.tasks.add(task)
    task.add_done_callback(binding.tasks.discard)
    binding.inflight = True
    return task


def test_the_runner_is_always_managed_because_it_is_this_process() -> None:
    supervisor = PickAndPlaceTaskSupervisor(binding=PickAndPlaceBinding())
    assert supervisor.is_managed_running("pick_and_place") is True


def test_stop_with_no_run_in_flight_is_a_successful_no_op() -> None:
    supervisor = PickAndPlaceTaskSupervisor(binding=PickAndPlaceBinding())
    result = supervisor.stop("pick_and_place")
    assert result.ok
    assert "no pick and place run in flight" in result.message


def test_stop_cancels_the_run_from_a_worker_thread() -> None:
    async def scenario():
        binding = PickAndPlaceBinding()
        seen: list[str] = []

        async def long_run() -> None:
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                seen.append("cancelled")
                raise
            finally:
                binding.inflight = False

        task = _track(binding, long_run())
        await asyncio.sleep(0)  # let the run start
        supervisor = PickAndPlaceTaskSupervisor(binding=binding, timeout_seconds=5.0)
        result = await asyncio.to_thread(supervisor.stop, "pick_and_place")
        await asyncio.sleep(0)
        return result, task, seen, binding

    result, task, seen, binding = asyncio.run(scenario())
    assert result.ok
    assert "cancelled 1 run(s)" in result.message
    assert task.cancelled()
    assert seen == ["cancelled"]
    assert binding.inflight is False
    assert binding.tasks == set()


def test_stop_cancels_a_scan_run_from_a_worker_thread() -> None:
    async def scenario():
        scan = Scan3dMapBinding()
        seen: list[str] = []

        async def long_run() -> None:
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                seen.append("cancelled")
                raise
            finally:
                scan.inflight = False

        scan.loop = asyncio.get_running_loop()
        task = asyncio.create_task(long_run())
        scan.tasks.add(task)
        task.add_done_callback(scan.tasks.discard)
        scan.inflight = True
        await asyncio.sleep(0)
        supervisor = PickAndPlaceTaskSupervisor(
            binding=PickAndPlaceBinding(), scan=scan, timeout_seconds=5.0
        )
        result = await asyncio.to_thread(supervisor.stop, "pick_and_place")
        await asyncio.sleep(0)
        return result, task, seen, scan

    result, task, seen, scan = asyncio.run(scenario())
    assert result.ok
    assert "cancelled 1 run(s)" in result.message
    assert task.cancelled()
    assert seen == ["cancelled"]
    assert scan.inflight is False
    assert scan.tasks == set()


def test_a_run_that_refuses_to_stop_is_reported_not_hidden() -> None:
    """A stop the lifecycle cannot confirm must come back False so it publishes
    `failed`, never `idle` (P1 order)."""

    async def scenario():
        binding = PickAndPlaceBinding()

        async def stubborn_run() -> None:
            swallowed = 0
            while True:
                try:
                    await asyncio.sleep(60)
                except asyncio.CancelledError:
                    swallowed += 1
                    if swallowed >= 2:
                        raise
                    # the first cancel is swallowed: the run outlives the budget

        task = _track(binding, stubborn_run())
        await asyncio.sleep(0)
        supervisor = PickAndPlaceTaskSupervisor(binding=binding, timeout_seconds=0.2)
        result = await asyncio.to_thread(supervisor.stop, "pick_and_place")
        # clean up so the loop can close: the second cancel is honoured
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return result

    result = asyncio.run(scenario())
    assert not result.ok
    assert "did not stop within 0.2s" in result.message


def test_stop_without_a_loop_reference_does_not_guess() -> None:
    async def scenario():
        binding = PickAndPlaceBinding()
        task = asyncio.create_task(asyncio.sleep(60))
        binding.tasks.add(task)
        # loop deliberately not recorded: the admission path always records it,
        # but a supervisor must not cancel on a loop it was never told about.
        supervisor = PickAndPlaceTaskSupervisor(binding=binding, timeout_seconds=0.2)
        result = await asyncio.to_thread(supervisor.stop, "pick_and_place")
        task.cancel()
        return result

    result = asyncio.run(scenario())
    assert not result.ok
    assert "event loop unavailable" in result.message
