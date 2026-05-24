import React, { useEffect, useState } from "react";
import { Monitor, Usb, Keyboard, ClipboardList, Loader2, AlertCircle, Maximize2 } from "lucide-react";
import { fetchAgentLogs } from "../services/api";

function parseEventData(data) {
    if (!data) return null;
    if (typeof data !== 'string') return data;
    try {
        return JSON.parse(data);
    } catch (e) {
        return { raw: data };
    }
}

function getEventIcon(eventType) {
    const type = String(eventType).toLowerCase();
    if (type.includes("keystroke")) return <Keyboard className="h-4 w-4 text-emerald-500" />;
    if (type.includes("clipboard")) return <ClipboardList className="h-4 w-4 text-cyan-500" />;
    return <AlertCircle className="h-4 w-4 text-slate-500" />;
}

// ─── USB: Deduplicate drive list across log entries ───────────────────────────
// The endpoint sends a snapshot of ALL currently-connected drives every beacon.
// We only want to show drives that appear in the LATEST snapshot (i.e. currently
// plugged in), not every historical snapshot — otherwise we get 183 "events".
function extractCurrentDrives(usbLogs) {
    if (!usbLogs.length) return [];
    // The newest log is index 0 (already sorted desc by backend)
    const latestLog = usbLogs[0];
    const data = parseEventData(latestLog.event_data);
    if (!data) return [];

    // payload: { "drives": ["C:\\", "D:\\", "E:\\"] }  or  { "drives": [{ letter, label, type }, ...] }
    const drives = data.drives || data.usb_drives || data.connected_drives;
    if (!Array.isArray(drives)) return [];

    return drives.map((drive, idx) => ({
        id: idx,
        letter: typeof drive === 'string' ? drive : (drive.letter || drive.drive_letter || drive.path || String(drive)),
        label: typeof drive === 'object' ? (drive.label || drive.name || drive.description || "") : "",
        driveType: typeof drive === 'object' ? (drive.type || drive.drive_type || "") : "",
        timestamp: latestLog.timestamp,
    }));
}

export default function LogsTable({ agentId, onFullScreen, isFullScreen, fullScreenView }) {
    const [logs, setLogs] = useState([]);
    const [isLoading, setIsLoading] = useState(true);

    useEffect(() => {
        let isMounted = true;
        const getLogs = async () => {
            if (!agentId) return;
            try {
                const data = await fetchAgentLogs(agentId);
                if (isMounted) {
                    setLogs(Array.isArray(data) ? data : []);
                    setIsLoading(false);
                }
            } catch (error) {
                console.error("Failed to fetch logs:", error);
                if (isMounted) setIsLoading(false);
            }
        };
        getLogs();
        const interval = setInterval(getLogs, 5000);
        return () => {
            isMounted = false;
            clearInterval(interval);
        };
    }, [agentId]);

    const rawActiveWindowLogs = logs.filter(l => String(l.event_type).toLowerCase().includes("active_window") || String(l.event_type).toLowerCase().includes("window"));
    const activeWindowLogs = rawActiveWindowLogs.filter((log, index, arr) => {
        if (index === arr.length - 1) return true;
        const previousLogInTime = arr[index + 1];
        return log.event_data !== previousLogInTime.event_data;
    });
    const usbLogs         = logs.filter(l => String(l.event_type).toLowerCase().includes("usb"));
    const browserHistoryLogs = logs.filter(l => String(l.event_type).toLowerCase() === "browser_history");
    const generalLogs     = logs.filter(l =>
        String(l.event_type).toLowerCase().includes("keystroke") ||
        String(l.event_type).toLowerCase().includes("clipboard") ||
        String(l.event_type).toLowerCase().includes("system_error")
    );

    // Only show the currently connected drives (latest snapshot), not all historical logs
    const currentDrives = extractCurrentDrives(usbLogs);
    
    // Split drives without filtering out C:
    const systemDrives = currentDrives.filter(d => {
        const type = String(d.driveType).toLowerCase();
        const letter = String(d.letter).toUpperCase();
        return letter.startsWith('C') || type.includes('fixed') || type.includes('local');
    });

    const externalDrives = currentDrives.filter(d => {
        const type = String(d.driveType).toLowerCase();
        const letter = String(d.letter).toUpperCase();
        const label = String(d.label).trim();
        
        // Ignore any device that is not strictly removable AND has an empty label
        if (!type.includes('removable') && label === '') return false;
        
        return !letter.startsWith('C') && (type.includes('removable') || type.includes('external'));
    });

    if (isLoading && logs.length === 0) {
        return (
            <div className="flex h-64 items-center justify-center rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a]">
                <Loader2 className="h-8 w-8 animate-spin text-emerald-500" />
            </div>
        );
    }

    const activeWindowContent = (
        <div className={`flex flex-col rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] shadow-sm overflow-hidden ${isFullScreen ? 'h-full' : ''}`}>
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-4 py-3 bg-slate-50 dark:bg-slate-900/50">
                <div className="flex items-center gap-2">
                    <Monitor className="h-4 w-4 text-blue-500" />
                    <h3 className="font-semibold text-slate-800 dark:text-slate-200">Active Window History</h3>
                </div>
                {!isFullScreen && onFullScreen && (
                    <button onClick={() => onFullScreen('logs')} className="text-slate-400 hover:text-slate-200">
                        <Maximize2 className="h-4 w-4" />
                    </button>
                )}
            </div>
            <div className="flex-1 overflow-auto p-4 space-y-3 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-transparent [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-slate-300 dark:[&::-webkit-scrollbar-thumb]:bg-slate-700">
                {activeWindowLogs.length === 0 ? (
                    <p className="text-center text-sm text-slate-500 mt-10">No window activity recorded.</p>
                ) : (
                    activeWindowLogs.map(log => {
                        const data = parseEventData(log.event_data);
                        const rawWindow = data?.active_window || data?.window || data?.app || data?.title;
                        let appName = "Unknown Application";
                        let windowTitle = "No title available";

                        if (rawWindow && typeof rawWindow === 'string' && rawWindow.trim()) {
                            const parts = rawWindow.split(' - ');
                            if (parts.length >= 2) {
                                appName = parts[parts.length - 1].trim();
                                windowTitle = parts.slice(0, parts.length - 1).join(' - ').trim();
                            } else {
                                appName = rawWindow.trim();
                                windowTitle = "";
                            }
                        } else if (rawWindow && typeof rawWindow === 'object') {
                            appName = rawWindow.app || rawWindow.process || rawWindow.name || "Unknown";
                            windowTitle = rawWindow.title || rawWindow.caption || "";
                        }

                        const browserHistory = data?.browser_history;

                        return (
                            <div key={log.id} className="p-3 rounded-lg border border-slate-100 dark:border-slate-800/60 bg-slate-50/50 dark:bg-slate-900/30">
                                <div className="flex justify-between items-start mb-1">
                                    <span className="font-semibold text-blue-600 dark:text-blue-400 text-sm truncate max-w-[70%]">
                                        {appName}
                                    </span>
                                    <span className="text-[10px] text-slate-500 whitespace-nowrap ml-2">
                                        {new Date(log.timestamp).toLocaleTimeString()}
                                    </span>
                                </div>
                                {windowTitle && (
                                    <p className="text-xs text-slate-600 dark:text-slate-300 break-words">
                                        {windowTitle}
                                    </p>
                                )}
                                {browserHistory && typeof browserHistory === 'string' && browserHistory.trim() && (
                                    <p className="text-[10px] text-cyan-600 dark:text-cyan-400 mt-1 truncate">
                                        🌐 {browserHistory}
                                    </p>
                                )}
                            </div>
                        );
                    })
                )}
            </div>
        </div>
    );

    const usbContent = (
        <div className={`flex flex-col rounded-xl border border-amber-200 dark:border-amber-900/30 bg-white dark:bg-[#0f172a] shadow-sm overflow-hidden ${isFullScreen ? 'h-full' : ''}`}>
            <div className="flex items-center justify-between border-b border-amber-100 dark:border-amber-900/50 px-4 py-3 bg-amber-50/50 dark:bg-amber-950/20">
                <div className="flex items-center gap-2">
                    <Usb className="h-4 w-4 text-amber-500" />
                    <h3 className="font-semibold text-amber-700 dark:text-amber-500">USB Detection</h3>
                    {externalDrives.length > 0 && (
                        <span className="ml-2 rounded-full bg-amber-100 dark:bg-amber-900/40 px-2 py-0.5 text-[10px] font-bold text-amber-600 dark:text-amber-400">
                            {externalDrives.length} Connected
                        </span>
                    )}
                </div>
                {!isFullScreen && onFullScreen && (
                    <button onClick={() => onFullScreen('usb')} className="text-slate-400 hover:text-slate-200">
                        <Maximize2 className="h-4 w-4" />
                    </button>
                )}
            </div>
            <div className="flex-1 overflow-auto p-4 space-y-6 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-transparent [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-amber-200 dark:[&::-webkit-scrollbar-thumb]:bg-amber-900">
                {/* Top Section */}
                <div>
                    <h4 className="text-xs font-bold text-slate-500 uppercase tracking-wider mb-3">All System Drives</h4>
                    <div className="space-y-3">
                        {systemDrives.length === 0 ? (
                            <p className="text-xs text-slate-500">No drives detected.</p>
                        ) : (
                            systemDrives.map(drive => (
                                <div key={drive.id} className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/30">
                                    <p className="text-sm font-medium text-slate-800 dark:text-slate-200 font-mono">
                                        Drive: {drive.letter}
                                    </p>
                                    {drive.label && <p className="text-xs text-slate-500 mt-0.5">Label: {drive.label}</p>}
                                    {drive.driveType && <p className="text-xs text-slate-500 mt-0.5 capitalize">Type: {drive.driveType}</p>}
                                </div>
                            ))
                        )}
                    </div>
                </div>

                {/* Bottom Section */}
                <div>
                    <h4 className="text-xs font-bold text-amber-600 dark:text-amber-500 uppercase tracking-wider mb-3">External / Removable</h4>
                    <div className="space-y-3">
                        {externalDrives.length === 0 ? (
                            <p className="text-xs text-emerald-600 dark:text-emerald-500 bg-emerald-50 dark:bg-emerald-950/30 px-3 py-2 rounded border border-emerald-200 dark:border-emerald-900/50">
                                No external drives detected.
                            </p>
                        ) : (
                            externalDrives.map(drive => (
                                <div key={drive.id} className="p-3 rounded-lg border border-amber-200 dark:border-amber-800/60 bg-amber-50 dark:bg-amber-900/20">
                                    <div className="flex justify-between items-start mb-1">
                                        <span className="text-xs font-bold uppercase tracking-wider text-amber-600 dark:text-amber-400">
                                            CONNECTED
                                        </span>
                                        <span className="text-[10px] text-slate-500 whitespace-nowrap ml-2">
                                            {new Date(drive.timestamp).toLocaleTimeString()}
                                        </span>
                                    </div>
                                    <p className="text-sm font-medium text-slate-800 dark:text-slate-200 mt-1 font-mono">
                                        Drive: {drive.letter}
                                    </p>
                                    {drive.label && <p className="text-xs text-slate-500 mt-0.5">Label: {drive.label}</p>}
                                    {drive.driveType && <p className="text-xs text-slate-500 mt-0.5 capitalize">Type: {drive.driveType}</p>}
                                </div>
                            ))
                        )}
                    </div>
                </div>
            </div>
        </div>
    );

    const browserContent = (
        <div className={`flex flex-col rounded-xl border border-purple-200 dark:border-purple-900/30 bg-white dark:bg-[#0f172a] shadow-sm overflow-hidden ${isFullScreen ? 'h-full' : ''}`}>
            <div className="flex items-center justify-between border-b border-purple-100 dark:border-purple-900/50 px-4 py-3 bg-purple-50/50 dark:bg-purple-950/20">
                <div className="flex items-center gap-2">
                    <Monitor className="h-4 w-4 text-purple-500" />
                    <h3 className="font-semibold text-purple-700 dark:text-purple-500">Browser History</h3>
                </div>
                {!isFullScreen && onFullScreen && (
                    <button onClick={() => onFullScreen('browser')} className="text-slate-400 hover:text-slate-200">
                        <Maximize2 className="h-4 w-4" />
                    </button>
                )}
            </div>
            <div className="flex-1 overflow-auto p-4 space-y-3 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-transparent [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-purple-200 dark:[&::-webkit-scrollbar-thumb]:bg-purple-900">
                {browserHistoryLogs.length === 0 ? (
                    <div className="flex flex-col items-center justify-center h-full text-purple-600 dark:text-purple-500">
                        <span className="bg-purple-50 dark:bg-purple-950/30 px-4 py-2 rounded-full border border-purple-200 dark:border-purple-900/50 text-sm">
                            No browser history recorded.
                        </span>
                    </div>
                ) : (
                    browserHistoryLogs.map(log => {
                        const data = parseEventData(log.event_data);
                        let historyArray = [];
                        if (data && typeof data === 'object') {
                            historyArray = data.browser_history || (data.payload && data.payload.browser_history) || [];
                        } else if (Array.isArray(data)) {
                            historyArray = data;
                        }
                        
                        return (
                            <div key={log.id} className="mb-4">
                                <div className="text-[10px] text-slate-500 mb-1 border-b border-slate-100 dark:border-slate-800 pb-1">
                                    Log received at: {new Date(log.timestamp).toLocaleTimeString()}
                                </div>
                                {historyArray.length === 0 ? (
                                    <p className="text-xs text-slate-500">No entries in this log.</p>
                                ) : (
                                    historyArray.map((entry, idx) => (
                                        <div key={idx} className="p-2 rounded-lg border border-purple-200 dark:border-purple-800/60 bg-purple-50 dark:bg-purple-900/20 mb-2">
                                            <p className="text-sm font-semibold text-purple-700 dark:text-purple-400 truncate">
                                                {entry.title || "No title"}
                                            </p>
                                            <a href={entry.url} target="_blank" rel="noreferrer" className="text-xs text-blue-500 hover:underline truncate block my-1">
                                                {entry.url}
                                            </a>
                                            {entry.visit_time && (
                                                <p className="text-[10px] text-slate-500">{entry.visit_time}</p>
                                            )}
                                        </div>
                                    ))
                                )}
                            </div>
                        );
                    })
                )}
            </div>
        </div>
    );

    const feedContent = (
        <div className={`flex flex-col rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] shadow-sm overflow-hidden ${isFullScreen ? 'h-full' : ''}`}>
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-4 py-3 bg-slate-50 dark:bg-slate-900/50">
                <div className="flex items-center gap-2">
                    <div className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse"></div>
                    <h3 className="font-semibold text-slate-800 dark:text-slate-200">General Live Feed</h3>
                </div>
                {!isFullScreen && onFullScreen && (
                    <button onClick={() => onFullScreen('feed')} className="text-slate-400 hover:text-slate-200">
                        <Maximize2 className="h-4 w-4" />
                    </button>
                )}
            </div>
            <div className="flex-1 overflow-auto p-4 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-transparent [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-slate-300 dark:[&::-webkit-scrollbar-thumb]:bg-slate-700">
                {generalLogs.length === 0 ? (
                    <p className="text-center text-sm text-slate-500 mt-10">No recent keystrokes or clipboard events.</p>
                ) : (
                    <table className="w-full text-left text-sm">
                        <thead className="sticky top-0 bg-white dark:bg-[#0f172a] text-slate-500 dark:text-slate-400">
                            <tr>
                                <th className="pb-2 font-medium">Time</th>
                                <th className="pb-2 font-medium">Type</th>
                                <th className="pb-2 font-medium">Data</th>
                            </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                            {generalLogs.map(log => {
                                const cleanType = String(log.event_type)
                                    .replace('LogEventType.', '')
                                    .replace(/_/g, " ");

                                const parsed = parseEventData(log.event_data);
                                let displayData = "";
                                if (String(log.event_type).toLowerCase().includes("clipboard")) {
                                    if (parsed && typeof parsed === 'object') {
                                        displayData = parsed.clipboard_text !== undefined ? String(parsed.clipboard_text) : "No clipboard text field found.";
                                    } else {
                                        displayData = String(parsed || "");
                                    }
                                } else if (parsed && typeof parsed === 'object') {
                                    displayData =
                                        parsed.text          ||
                                        parsed.content       ||
                                        parsed.clipboard_text||
                                        parsed.key           ||
                                        parsed.keys          ||
                                        parsed.keystroke     ||
                                        parsed.char          ||
                                        parsed.data          ||
                                        parsed.raw           ||
                                        (Object.keys(parsed).length > 0
                                            ? JSON.stringify(parsed)
                                            : "");
                                } else {
                                    displayData = String(parsed || "");
                                }

                                return (
                                    <tr key={log.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/30 transition-colors">
                                        <td className="py-3 pr-4 text-xs text-slate-500 whitespace-nowrap align-top">
                                            {new Date(log.timestamp).toLocaleTimeString()}
                                        </td>
                                        <td className="py-3 pr-4 align-top">
                                            <div className="flex items-center gap-2 text-xs font-semibold text-slate-700 dark:text-slate-300 uppercase tracking-wider">
                                                {getEventIcon(log.event_type)}
                                                {cleanType}
                                            </div>
                                        </td>
                                        <td className="py-3 font-mono text-xs text-slate-800 dark:text-slate-300 break-all whitespace-pre-wrap align-top">
                                            {displayData || <span className="text-slate-400 italic">empty</span>}
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                )}
            </div>
        </div>
    );

    if (isFullScreen) {
        if (fullScreenView === 'logs') return activeWindowContent;
        if (fullScreenView === 'usb') return usbContent;
        if (fullScreenView === 'browser') return browserContent;
        if (fullScreenView === 'feed') return feedContent;
    }

    return (
        <div className="flex flex-col gap-4">
            <div className="grid grid-cols-1 md:grid-cols-2 h-[400px] gap-4">
                {activeWindowContent}
                {usbContent}
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 h-[350px] gap-4">
                {browserContent}
                {feedContent}
            </div>
        </div>
    );
}