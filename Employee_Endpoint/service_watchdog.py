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


class EndpointWatchdogService(win32serviceutil.ServiceFramework):
	"""Windows service wrapper for the endpoint monitoring loop."""

	_svc_name_ = SERVICE_NAME
	_svc_display_name_ = SERVICE_DISPLAY_NAME
	_svc_description_ = SERVICE_DESCRIPTION

	def __init__(self, args):
		super().__init__(args)
		self.stop_event = win32event.CreateEvent(None, 0, 0, None)
		self.logger = _build_logger()
		self.courier = None
		self.agent_id = None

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
		"""Execute one monitoring pass, collecting data and talking to the backend."""
		_ensure_module_path()

		try:
			import monitoring_core
			import network_client
			import socket
			import platform

			if self.courier is None:
				self.courier = network_client.EndpointCourier()

			# 0. Registration Phase
			if self.agent_id is None:
				hostname = socket.gethostname()
				ip_address = socket.gethostbyname(hostname)
				os_version = platform.platform()
				
				self.agent_id = self.courier.register_agent(hostname, ip_address, os_version)
				if self.agent_id is None:
					self.logger.warning("Failed to register agent. Backend might be offline. Retrying next cycle.")
					time.sleep(5)
					return
				self.logger.info(f"Agent registered successfully with ID: {self.agent_id}")

			# 1. Collect Telemetry
			processes = monitoring_core.get_running_processes()
			drives = monitoring_core.detect_current_drives()
			peripherals = monitoring_core.detect_peripheral_drives(drives)

			# 2. Upload Telemetry separately
			self.courier.upload_telemetry(self.agent_id, "processes", {"processes": processes})
			self.courier.upload_telemetry(self.agent_id, "drives", {"drives": peripherals})

			# 3. Poll Beacon and Process remote commands
			commands = self.courier.poll_beacon(self.agent_id)
			for cmd in commands:
				if cmd and cmd.startswith("kill "):
					try:
						pid = int(cmd.split(" ")[1])
						self.logger.info(f"Received kill command for PID {pid}")
						success = monitoring_core.kill_process(pid)
						self.logger.info(f"Kill command for PID {pid} success: {success}")
					except ValueError:
						self.logger.error(f"Failed to parse PID from command: {cmd}")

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
