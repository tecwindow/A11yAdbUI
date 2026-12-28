"""Regression tests for the runtime stalls and unbounded buffers fixed on this branch.

Each test here pins one defect that made the application hang, freeze or grow without
limit during normal use. They are grouped because they share one theme: never wait while
holding a lock, and never buffer without a cap.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest

from a11yadbui.application.managers.command_manager import (
    CONSOLE_COMMAND_TIMEOUT,
    CONSOLE_MAX_OUTPUT_CHARS,
    CommandManager,
)
from a11yadbui.application.managers.device_manager import DeviceManager
from a11yadbui.application.managers.logcat_manager import LogcatManager
from a11yadbui.application.managers.operation_manager import OperationManager
from a11yadbui.application.managers.screen_manager import ScreenManager
from a11yadbui.core.commands.adb_command import AdbCommand
from a11yadbui.core.enums.device_state import DeviceState
from a11yadbui.core.events.event import DeviceDisconnectedEvent, DeviceListChangedEvent, Event
from a11yadbui.core.events.event_bus import EventBus
from a11yadbui.core.interfaces.adb import AdbResult
from a11yadbui.core.models.device import Device
from a11yadbui.core.operations.cancellation import CancellationToken
from a11yadbui.core.state.application_state import ApplicationState
from a11yadbui.infrastructure.bridge.socket_connection import DEFAULT_REQUEST_TIMEOUT
from a11yadbui.infrastructure.processes.subprocess_runner import SubprocessProcessRunner
from tests.mocks.fake_adb import FakeAdbClient

DEVICE = Device(serial="emulator-5554", state=DeviceState.CONNECTED, model="sdk_gphone")


class EndlessStreamClient(FakeAdbClient):
    """ADB client whose logcat stream never ends until the operation is cancelled."""

    def stream_command(
        self,
        command: AdbCommand,
        target_device: str | None = None,
        cancellation_token: CancellationToken | None = None,
    ) -> Iterator[str]:
        while True:
            if cancellation_token is not None and cancellation_token.is_cancelled:
                return
            yield "01-01 00:00:00.000  1  1 I Tag: line"
            time.sleep(0.005)


def _logcat_manager() -> tuple[LogcatManager, EventBus]:
    event_bus = EventBus()
    state = ApplicationState(devices=[DEVICE], current_device=DEVICE)
    manager = LogcatManager(
        adb_client=EndlessStreamClient(devices=[DEVICE]),
        operation_manager=OperationManager(event_bus=event_bus, state=state),
        event_bus=event_bus,
        state=state,
        buffer_capacity=100,
    )
    return manager, event_bus


def test_disconnect_does_not_wait_for_the_logcat_worker() -> None:
    """A disconnect must not stall the device monitor thread (and the UI behind it).

    The handler runs on the monitor thread while DeviceManager holds its own lock. It used
    to join the streaming worker while holding this manager's reentrant lock, which the
    worker's own teardown needs: both sides blocked for the full join timeout on every
    unplug.
    """
    manager, event_bus = _logcat_manager()
    assert manager.start_logcat(DEVICE.serial).success
    time.sleep(0.1)
    assert manager.is_streaming

    started = time.monotonic()
    event_bus.publish(DeviceDisconnectedEvent(serial=DEVICE.serial))
    elapsed = time.monotonic() - started

    assert elapsed < 0.5, f"disconnect handling blocked for {elapsed:.2f}s"
    assert not manager.is_streaming


def test_logcat_teardown_can_take_the_lock_while_stopping() -> None:
    """stop_logcat must release the lock before joining, or the worker can never finish."""
    manager, _ = _logcat_manager()
    assert manager.start_logcat(DEVICE.serial).success
    time.sleep(0.1)

    took_the_lock: list[bool] = []

    def probe() -> None:
        acquired = manager._lock.acquire(timeout=1.5)
        took_the_lock.append(acquired)
        if acquired:
            manager._lock.release()

    manager.stop_logcat()
    thread = threading.Thread(target=probe)
    thread.start()
    thread.join(timeout=3.0)

    assert took_the_lock == [True]
    assert not manager.is_streaming


def test_switching_devices_restarts_the_stream_without_stalling() -> None:
    """Starting a stream for another device stops the previous one and does not deadlock."""
    other = Device(serial="emulator-5556", state=DeviceState.CONNECTED, model="sdk_gphone")
    event_bus = EventBus()
    state = ApplicationState(devices=[DEVICE, other], current_device=DEVICE)
    manager = LogcatManager(
        adb_client=EndlessStreamClient(devices=[DEVICE, other]),
        operation_manager=OperationManager(event_bus=event_bus, state=state),
        event_bus=event_bus,
        state=state,
        buffer_capacity=100,
    )
    assert manager.start_logcat(DEVICE.serial).success
    time.sleep(0.1)

    started = time.monotonic()
    assert manager.start_logcat(other.serial).success
    elapsed = time.monotonic() - started

    assert elapsed < 1.0, f"switching devices blocked for {elapsed:.2f}s"
    time.sleep(0.1)
    assert manager.is_streaming
    manager.stop_logcat()


def test_console_commands_are_bounded_in_time_and_output() -> None:
    """A typed command must not be able to hang the operation or grow without limit.

    `adb shell` with no arguments waits for input forever and `shell cat /dev/urandom`
    prints forever: without these bounds the worker thread never returned and memory grew
    until the application died.
    """
    event_bus = EventBus()
    state = ApplicationState(devices=[DEVICE], current_device=DEVICE)
    client = FakeAdbClient(devices=[DEVICE])
    manager = CommandManager(
        adb_client=client,
        operation_manager=OperationManager(event_bus=event_bus, state=state),
        event_bus=event_bus,
        state=state,
    )

    manager.execute_adb_command("devices")
    manager.execute_shell_command("ls", serial=DEVICE.serial)

    assert client.execute_kwargs, "no command reached the ADB client"
    for call in client.execute_kwargs:
        assert call["timeout"] == CONSOLE_COMMAND_TIMEOUT
        assert call["max_output_bytes"] == CONSOLE_MAX_OUTPUT_CHARS


@pytest.mark.skipif(sys.platform != "win32", reason="uses a Windows shell one-liner")
def test_runner_caps_output_and_stops_the_process() -> None:
    """A process that prints without end is truncated and terminated, not buffered whole."""
    runner = SubprocessProcessRunner()
    try:
        result = runner.run(
            executable=sys.executable,
            args=["-c", "import sys\nwhile True: sys.stdout.write('x' * 4096)"],
            timeout=30.0,
            max_output_bytes=64 * 1024,
        )
    finally:
        runner.close()

    assert len(result.stdout) <= 64 * 1024
    assert "truncated" in result.stderr.lower()


def test_runner_keeps_uncapped_runs_intact() -> None:
    """Without a cap the runner still returns the whole output, byte for byte."""
    runner = SubprocessProcessRunner()
    try:
        result = runner.run(
            executable=sys.executable,
            args=["-c", "print('hello output')"],
            timeout=30.0,
        )
    finally:
        runner.close()

    assert result.exit_code == 0
    assert "hello output" in result.stdout


def test_runner_timeout_handler_does_not_wait_forever(monkeypatch: pytest.MonkeyPatch) -> None:
    """After a timeout the runner must not block in communicate() with no bound.

    A detached grandchild can inherit the pipes and outlive the killed process tree; the
    unbounded second communicate() then never returned and the worker thread was lost.
    """
    calls: list[float | None] = []

    class HangingPopen(subprocess.Popen):  # type: ignore[type-arg]
        def communicate(self, input: Any = None, timeout: float | None = None) -> tuple[Any, Any]:
            calls.append(timeout)
            if len(calls) == 1:
                raise subprocess.TimeoutExpired(cmd="x", timeout=timeout or 0.0)
            assert timeout is not None, "the post-timeout communicate() must be bounded"
            raise subprocess.TimeoutExpired(cmd="x", timeout=timeout)

    monkeypatch.setattr(subprocess, "Popen", HangingPopen)
    runner = SubprocessProcessRunner()
    try:
        result = runner.run(
            executable=sys.executable,
            args=["-c", "pass"],
            timeout=0.05,
        )
    finally:
        runner.close()

    assert result.exit_code == -1
    assert calls[0] == pytest.approx(0.05)
    assert calls[1] is not None, "the post-timeout communicate() must be bounded"


def test_device_refresh_publishes_events_after_committing_state() -> None:
    """Handlers must see the state the event describes, not the state before it."""
    event_bus = EventBus()
    state = ApplicationState()
    manager = DeviceManager(
        adb_client=FakeAdbClient(devices=[DEVICE]),
        event_bus=event_bus,
        state=state,
    )
    seen: list[list[str]] = []

    def record(event: Event) -> None:
        seen.append([d.serial for d in state.devices])

    event_bus.subscribe(DeviceListChangedEvent, record)
    manager.refresh_devices()

    assert seen == [[DEVICE.serial]], "the device list was still empty when the event fired"


def test_device_refresh_leaves_the_state_lock_free_during_the_adb_call() -> None:
    """Selecting a device from the UI must not wait behind `adb devices`.

    The query can take seconds (it also starts the ADB server), and the UI thread takes
    the same lock on every selection, so holding it across the query froze the table.
    """
    event_bus = EventBus()
    state = ApplicationState()
    lock_was_free: list[bool] = []

    class SlowClient(FakeAdbClient):
        def get_devices(self) -> list[Device]:
            acquired = manager._lock.acquire(timeout=1.0)
            lock_was_free.append(acquired)
            if acquired:
                manager._lock.release()
            return [DEVICE]

    manager = DeviceManager(
        adb_client=SlowClient(devices=[DEVICE]),
        event_bus=event_bus,
        state=state,
    )
    manager.refresh_devices()

    assert lock_was_free == [True], "the state lock was held across the ADB query"


def test_stopping_a_recording_only_targets_our_own_process() -> None:
    """The broad `pidof screenrecord` fallback is gone: it killed other tools' recordings."""
    event_bus = EventBus()
    state = ApplicationState(devices=[DEVICE], current_device=DEVICE)
    client = FakeAdbClient(
        devices=[DEVICE],
        responses={"pkill": AdbResult(exit_code=1, stdout="", stderr="no match")},
    )
    manager = ScreenManager(
        adb_client=client,
        operation_manager=OperationManager(event_bus=event_bus, state=state),
        event_bus=event_bus,
        state=state,
    )

    manager.stop_screen_recording(DEVICE.serial)

    issued = [" ".join([c.command, *c.arguments]) for c in client.executed_commands]
    assert any("pkill" in cmd for cmd in issued)
    assert not any("pidof" in cmd for cmd in issued), "the device-wide fallback is back"
    assert all(call["timeout"] is not None for call in client.execute_kwargs)


def test_bridge_client_waits_longer_than_the_device() -> None:
    """The desktop must outwait the companion app's own 30s request timeout.

    If both expired together the device's late answer would arrive after the next request
    had gone out, and the mismatched request id would drop a healthy connection.
    """
    assert DEFAULT_REQUEST_TIMEOUT > 30.0
