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
import winreg
import uuid
import configparser

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("endpoint.log"),
        logging.StreamHandler(sys.stdout)
    ]
)


SERVICE_NAME = "EmployeeEndpointWatchdog"
SERVICE_DISPLAY_NAME = "Employee Endpoint Watchdog"
SERVICE_DESCRIPTION = (
	"Starts and supervises the endpoint monitoring core as a Windows service."
)

def _get_hardware_id() -> str:
	try:
		with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
			return winreg.QueryValueEx(key, "MachineGuid")[0]
	except Exception:
		return str(uuid.getnode())


def _ensure_module_path() -> None:
	"""Add the endpoint folder to sys.path when running as a service.

	Windows services often start with a system working directory, not the folder
	that contains this script. Adding the script directory explicitly keeps the
	sibling monitoring_core import reliable in both service and console modes.
	"""

	module_dir = os.path.dirname(os.path.abspath(__file__))
	if module_dir not in sys.path:
		sys.path.insert(0, module_dir)



class EndpointWatchdogService(win32serviceutil.ServiceFramework):
	"""Windows service wrapper for the endpoint monitoring loop."""

	_svc_name_ = SERVICE_NAME
	_svc_display_name_ = SERVICE_DISPLAY_NAME
	_svc_description_ = SERVICE_DESCRIPTION

	def __init__(self, args):
		super().__init__(args)
		self.stop_event = win32event.CreateEvent(None, 0, 0, None)
		self.logger = logging.getLogger(SERVICE_NAME)
		self.courier = None
		self.agent_id = None
		self.base_url = None   # Set by _discover_server() after resolution
		self.last_known_hostname = None

	def _load_saved_agent_id(self) -> int | None:
		try:
			config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.ini')
			config = configparser.ConfigParser()
			config.read(config_path)
			if 'Identity' in config and 'agent_id' in config['Identity']:
				return int(config['Identity']['agent_id'])
		except Exception:
			pass
		return None

	def _save_agent_id(self, agent_id: int) -> None:
		try:
			config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.ini')
			config = configparser.ConfigParser()
			config.read(config_path)
			if 'Identity' not in config:
				config.add_section('Identity')
			config['Identity']['agent_id'] = str(agent_id)
			with open(config_path, 'w') as f:
				config.write(f)
		except Exception:
			pass

	def SvcStop(self):
		"""Tell the Service Control Manager that shutdown is in progress."""

		self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
		servicemanager.LogInfoMsg("Stop request received by watchdog service.")
		win32event.SetEvent(self.stop_event)

	def SvcDoRun(self):
		"""Service entry point called by pywin32.

		Phase 1: Discover the admin backend (retry every 60s on failure).
		Phase 2: Enter the main monitoring loop once a verified URL is in hand.
		"""
		servicemanager.LogInfoMsg("Watchdog service starting.")
		self.logger.info("Service loop started.")

		# ── Phase 1: Server Discovery ──────────────────────────────────
		# Block here until we have a verified backend URL or the service
		# is stopped by the SCM.  All timeouts inside the resolver are
		# bounded so we always return to check the stop event.
		if not self._discover_server():
			# _discover_server returns False only when the stop event fires.
			self.logger.info("Service stopped during discovery phase.")
			return

		# ── Phase 2: Monitoring Loop ─────────────────────────────────
		self.main()

	def _discover_server(self) -> bool:
		"""Persistent server discovery loop with 60-second retry.

		Calls network_client.resolve_admin_backend() which runs the three-stage
		cascade (config.ini → DNS → UDP).  If all stages fail, we log a
		'Discovery Failed' message and wait 60 seconds before retrying.

		The wait is broken into 1-second increments so the service can
		respond to SCM stop requests without the full 60-second delay.

		Returns:
			True  — a verified base URL was obtained.
			False — the stop event was signalled before resolution succeeded.
		"""
		_ensure_module_path()
		import network_client

		_DISCOVERY_RETRY_SECONDS = 60

		while True:
			# Check if the service was asked to stop.
			wait_result = win32event.WaitForSingleObject(self.stop_event, 0)
			if wait_result == win32event.WAIT_OBJECT_0:
				return False

			self.logger.info("[Watchdog] Running multi-stage server discovery…")
			resolved_url = network_client.resolve_admin_backend()

			if resolved_url:
				self.base_url = resolved_url
				self.logger.info(
					"[Watchdog] Server discovered: %s", resolved_url
				)
				servicemanager.LogInfoMsg(
					f"Admin backend resolved at {resolved_url}."
				)
				return True

			# ── Discovery Failed — log and wait 60s before retrying ──────
			self.logger.warning(
				"[Watchdog] Discovery Failed. Retrying in %ds.",
				_DISCOVERY_RETRY_SECONDS,
			)
			servicemanager.LogWarningMsg(
				"Server discovery failed. Retrying in 60 seconds."
			)

			# Sleep in 1-second increments so SCM stop requests are honoured.
			elapsed = 0
			while elapsed < _DISCOVERY_RETRY_SECONDS:
				wait_result = win32event.WaitForSingleObject(self.stop_event, 1000)
				if wait_result == win32event.WAIT_OBJECT_0:
					return False
				elapsed += 1

	def _run_monitoring_iteration(self) -> None:
		"""Execute one monitoring pass, collecting data and talking to the backend."""
		_ensure_module_path()

		try:
			import monitoring_core
			import network_client
			import socket
			import platform

			if self.courier is None:
				# Create the courier with the pre-verified base URL from
				# the discovery phase.  set_base_url() derives the beacon
				# endpoint automatically.
				self.courier = network_client.EndpointCourier()
				if self.base_url:
					self.courier.set_base_url(self.base_url)
				self.courier.start()

			# 0. Registration Phase
			if self.agent_id is None:
				self.agent_id = self._load_saved_agent_id()

			if self.agent_id is None:
				hostname = socket.gethostname()
				ip_address = socket.gethostbyname(hostname)
				os_version = platform.platform()
				hardware_id = _get_hardware_id()
				
				self.agent_id = self.courier.register_agent(hostname, ip_address, os_version, hardware_id)
				if self.agent_id is None:
					self.logger.warning("Failed to register agent. Backend might be offline. Retrying next cycle.")
					time.sleep(5)
					return
				self._save_agent_id(self.agent_id)
				self.logger.info(f"Agent registered successfully with ID: {self.agent_id}")

			import queue
			import models

			processes = monitoring_core.get_running_processes()
			drives = monitoring_core.detect_current_drives()
			peripherals = monitoring_core.detect_peripheral_drives(drives)
			active_window = monitoring_core.get_active_window()
			screenshot = monitoring_core.capture_screenshot()
			browser_history = monitoring_core.extract_browser_history(hours_back=1)

			notifier_running = any(p.get("name", "").lower() == "notifierui.exe" for p in processes)

			current_hostname = socket.gethostname()
			if self.last_known_hostname is None:
				self.last_known_hostname = current_hostname

			has_drifted = (current_hostname != self.last_known_hostname)

			telemetry_events = [
				("processes", {"processes": processes}),
				("drives", {"drives": peripherals}),
				("active_window", {"active_window": active_window}),
				("screenshot", {"screenshot": screenshot}),
				("browser_history", {"browser_history": browser_history})
			]

			if has_drifted:
				telemetry_events.append((
					"security_alert", 
					{"message": f"Hostname changed from {self.last_known_hostname} to {current_hostname}"}
				))
				self.last_known_hostname = current_hostname

			if not notifier_running:
				telemetry_events.append((
					"security_alert",
					{"message": "notifierUI.exe is missing from the process list (UI Tampering)"}
				))

			for event_type, payload in telemetry_events:
				log = models.TelemetryLog(
					agent_id=str(self.agent_id),
					event_type=event_type,
					payload=payload,
					timestamp=time.time()
				)
				try:
					monitoring_core.telemetry_queue.put_nowait(log)
				except queue.Full:
					pass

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
