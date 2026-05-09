"""Windows Service watchdog for the endpoint engine.

This module is the Session 0 service host for the endpoint. It does not hold
sensor logic itself; instead, it loads the monitoring core from the sibling
module and supervises it inside a stable Windows Service control loop.
"""

from __future__ import annotations

import importlib
import logging
import os
import sys
import time
from typing import Callable, Optional

import servicemanager
import win32event
import win32service
import win32serviceutil


SERVICE_NAME = "EmployeeEndpointWatchdog"
SERVICE_DISPLAY_NAME = "Employee Endpoint Watchdog"
SERVICE_DESCRIPTION = (
	"Starts and supervises the endpoint monitoring core as a Windows service."
)


def _ensure_module_path() -> None:
	"""Add the endpoint folder to sys.path when running as a service.

	Windows services often start with a system working directory, not the folder
	that contains this script. Adding the script directory explicitly keeps the
	sibling monitoring_core import reliable in both service and console modes.
	"""

	module_dir = os.path.dirname(os.path.abspath(__file__))
	if module_dir not in sys.path:
		sys.path.insert(0, module_dir)


def _build_logger() -> logging.Logger:
	"""Create a small logger that is safe for service execution."""

	logger = logging.getLogger(SERVICE_NAME)
	if logger.handlers:
		return logger

	logger.setLevel(logging.INFO)
	handler = logging.StreamHandler()
	handler.setFormatter(
		logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
	)
	logger.addHandler(handler)
	return logger


def _resolve_monitoring_step() -> Optional[Callable[[], None]]:
	"""Locate the first usable entry point in monitoring_core.

	The service wrapper stays stable even if the sensor implementation changes
	naming later. We only require that the sensor module expose one callable
	entry point with a conventional name.
	"""

	_ensure_module_path()

	try:
		core_module = importlib.import_module("monitoring_core")
	except Exception as exc:  # pragma: no cover - service diagnostics only
		servicemanager.LogErrorMsg(f"monitoring_core import failed: {exc}")
		return None

	for candidate_name in ("run_cycle", "collect_snapshot", "main", "run"):
		candidate = getattr(core_module, candidate_name, None)
		if callable(candidate):
			return candidate

	servicemanager.LogInfoMsg(
		"monitoring_core imported, but no callable entry point was found yet."
	)
	return None


class EndpointWatchdogService(win32serviceutil.ServiceFramework):
	"""Windows service wrapper for the endpoint monitoring loop."""

	_svc_name_ = SERVICE_NAME
	_svc_display_name_ = SERVICE_DISPLAY_NAME
	_svc_description_ = SERVICE_DESCRIPTION

	def __init__(self, args):
		super().__init__(args)
		self.stop_event = win32event.CreateEvent(None, 0, 0, None)
		self.logger = _build_logger()
		self._monitoring_step = _resolve_monitoring_step()

	def SvcStop(self):
		"""Tell the Service Control Manager that shutdown is in progress."""

		self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
		servicemanager.LogInfoMsg("Stop request received by watchdog service.")
		win32event.SetEvent(self.stop_event)

	def SvcDoRun(self):
		"""Service entry point called by pywin32."""

		servicemanager.LogInfoMsg("Watchdog service starting.")
		self.logger.info("Service loop started.")
		self.main()

	def _run_monitoring_iteration(self) -> None:
		"""Execute one monitoring pass if the sensor core is ready."""

		if self._monitoring_step is None:
			# The service stays alive even while monitoring_core is still being
			# built. A short sleep keeps CPU usage negligible.
			time.sleep(5)
			return

		try:
			self._monitoring_step()
		except Exception as exc:  # pragma: no cover - runtime safety path
			self.logger.exception("Monitoring iteration failed: %s", exc)
			servicemanager.LogErrorMsg(f"Monitoring iteration failed: {exc}")
			time.sleep(2)

	def main(self) -> None:
		"""Primary watchdog loop.

		The loop waits on the stop event in short intervals so the service can
		respond quickly to control-manager stop requests without busy-waiting.
		"""

		servicemanager.LogInfoMsg("Watchdog loop entered.")

		while True:
			wait_result = win32event.WaitForSingleObject(self.stop_event, 1000)
			if wait_result == win32event.WAIT_OBJECT_0:
				break

			self._run_monitoring_iteration()

		servicemanager.LogInfoMsg("Watchdog loop exiting cleanly.")
		self.logger.info("Service loop stopped.")


def main() -> None:
	"""Console/service entry point used by pywin32."""

	win32serviceutil.HandleCommandLine(EndpointWatchdogService)


if __name__ == "__main__":
	main()
