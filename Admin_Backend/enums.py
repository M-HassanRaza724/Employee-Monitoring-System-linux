from enum import Enum

class LogEventType(str, Enum):
    PROCESS_SNAPSHOT = "Process_Snapshot"
    FLAGGED_PROCESS = "Flagged_Process"
    KEYSTROKE = "Keystroke"
    ACTIVE_WINDOW = "Active_Window"
    CLIPBOARD = "Clipboard"
    USB_EVENT = "USB_Event"
    SYSTEM_ERROR = "System_Error"
    BROWSER_HISTORY = "Browser_History"

class CommandStatus(str, Enum):
    PENDING = "Pending"
    SENT = "Sent"
    EXECUTED = "Executed"
    FAILED = "Failed"

class RemoteCommandStatus(str, Enum):
    PENDING = "pending"
    EXECUTING = "executing"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    FAILED = "failed"

class NotificationType(str, Enum):
    INFO = "Info"
    WARNING = "Warning"
    CRITICAL = "Critical"