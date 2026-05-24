import React, { useEffect, useState } from "react";
import { Maximize2, Loader2, AlertCircle } from "lucide-react";
import { fetchAgentLogs, killProcess } from "../services/api";

function parseEventData(eventData) {
    if (!eventData) return null;
    if (typeof eventData !== 'string') return eventData;
    try {
        return JSON.parse(eventData);
    } catch (e) {
        return { raw: eventData };
    }
}

function formatTime(timestamp) {
    if (!timestamp) return "Unknown";
    const raw = String(timestamp);
    const normalized = /[Zz]|[+-]\d{2}:\d{2}$/.test(raw) ? raw : raw + 'Z';
    return new Date(normalized).toLocaleString();
}

export default function ActiveProcesses({ agentId, onFullScreen, isFullScreen }) {
    const [processes, setProcesses] = useState([]);
    const [flaggedLogs, setFlaggedLogs] = useState([]);
    const [isLoading, setIsLoading] = useState(true);
    const [hasError, setHasError] = useState(false);
    const [killingPid, setKillingPid] = useState(null);
    const [searchQuery, setSearchQuery] = useState("");

    useEffect(() => {
        let isMounted = true;

        const fetchData = async () => {
            if (!agentId) return;

            try {
                // Fetch all logs to extract both Process Snapshots and Flagged Processes
                const logsResponse = await fetchAgentLogs(agentId);
                
                if (!Array.isArray(logsResponse)) {
                    throw new Error("Invalid logs response");
                }

                // 1. Unpack the latest Process Snapshot array
                const processLogs = logsResponse.filter(log => String(log.event_type).toLowerCase().includes('process_snapshot'));
                let latestProcesses = [];
                if (processLogs.length > 0) {
                    const latestSnapshot = processLogs[0]; // The newest log is always first
                    const parsedSnapshot = parseEventData(latestSnapshot.event_data);
                    
                    // Safely extract the processes array out of the JSON
                    if (Array.isArray(parsedSnapshot)) {
                        latestProcesses = parsedSnapshot;
                    } else if (parsedSnapshot && Array.isArray(parsedSnapshot.processes)) {
                        latestProcesses = parsedSnapshot.processes;
                    }
                }

                // 2. Unpack the Flagged Processes
                const flagged = logsResponse.filter(log => 
                    String(log.event_type).toLowerCase().includes('flagged') &&
                    !String(log.event_data).toLowerCase().includes('notifier')
                );

                let deduplicatedFlagged = flagged.map(log => {
                    const parsedData = parseEventData(log.event_data);
                    const msg = parsedData?.message || parsedData?.alert || parsedData?.reason || "";
                    let processName = parsedData?.name || parsedData?.process_name || parsedData?.exe || parsedData?.executable;
                    const pid = parsedData?.pid;
                    if (!processName && msg) {
                        const exeMatch = msg.match(/([\w\-. ]+\.exe)/i);
                        if (exeMatch) processName = exeMatch[1].trim();
                        else processName = msg;
                    }
                    return { ...log, processName, pid };
                });

                // Filter out historical logs of processes that have already been killed
                if (latestProcesses.length > 0) {
                    const activePids = new Set(latestProcesses.map(p => Number(p.pid)));
                    deduplicatedFlagged = deduplicatedFlagged.filter(log => log.pid && activePids.has(Number(log.pid)));
                }

                // Prevent multiple historical logs for the same currently running PID
                const seenPids = new Set();
                deduplicatedFlagged = deduplicatedFlagged.filter(log => {
                    if (seenPids.has(log.pid)) return false;
                    seenPids.add(log.pid);
                    return true;
                });

                if (isMounted) {
                    setProcesses(latestProcesses);
                    setFlaggedLogs(deduplicatedFlagged);
                    setHasError(false);
                    setIsLoading(false);
                }
            } catch (error) {
                console.error("Error fetching process data:", error);
                if (isMounted) {
                    setHasError(true);
                    setIsLoading(false);
                }
            }
        };

        fetchData();
        const intervalId = setInterval(fetchData, 5000);

        return () => {
            isMounted = false;
            clearInterval(intervalId);
        };
    }, [agentId]);

    const handleKillProcess = async (pid) => {
        if (!agentId) return;
        setKillingPid(pid);
        try {
            await killProcess(pid, agentId);
        } catch (error) {
            console.error("Failed to queue kill command:", error);
        } finally {
            setKillingPid(null);
        }
    };

    return (
        <div className={`grid grid-cols-1 ${isFullScreen ? 'md:grid-cols-2 h-full' : 'md:grid-cols-2 lg:grid-cols-2'} gap-4`}>
            
            {/* Process Snapshot Column (Table Format) */}
            <div className={`flex flex-col rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] shadow-sm ${isFullScreen ? 'h-full overflow-hidden' : 'h-[400px]'}`}>
                <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-4 py-3 bg-slate-50 dark:bg-slate-900/50 rounded-t-xl shrink-0">
                    <div className="flex items-center gap-2">
                        <div className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse"></div>
                        <h3 className="font-semibold text-slate-800 dark:text-slate-200">Process Snapshot</h3>
                        <span className="ml-2 rounded-full bg-slate-200 dark:bg-slate-800 px-2 py-0.5 text-xs text-slate-600 dark:text-slate-400">
                            {processes.length} Active
                        </span>
                    </div>
                    {!isFullScreen && onFullScreen && (
                        <button onClick={() => onFullScreen('processes')} className="p-1.5 text-slate-400 hover:text-slate-600 transition-colors">
                            <Maximize2 className="h-4 w-4" />
                        </button>
                    )}
                </div>
                
                <div className="px-4 py-2 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a]">
                    <input
                        type="text"
                        placeholder="Search processes..."
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                        className="w-full rounded-md border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-[#090e17] px-3 py-1.5 text-sm text-slate-900 dark:text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none focus:ring-1 focus:ring-cyan-500 transition-colors"
                    />
                </div>
                
                <div className="flex-1 overflow-auto p-0 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-transparent [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-slate-300 dark:[&::-webkit-scrollbar-thumb]:bg-slate-700">
                    {isLoading && processes.length === 0 ? (
                        <div className="flex flex-col items-center justify-center h-full text-slate-500">
                            <Loader2 className="h-6 w-6 animate-spin mb-2" />
                            <span>Loading processes...</span>
                        </div>
                    ) : hasError ? (
                        <div className="flex flex-col items-center justify-center h-full text-red-500">
                            <AlertCircle className="h-6 w-6 mb-2" />
                            <span>Failed to load process data</span>
                        </div>
                    ) : processes.length === 0 ? (
                        <div className="flex flex-col items-center justify-center h-full text-slate-500">
                            <span>No processes currently captured.</span>
                        </div>
                    ) : (() => {
                        const filteredProcesses = processes.filter(proc => {
                            const term = searchQuery.toLowerCase();
                            const pName = String(proc.name || proc.process_name || "").toLowerCase();
                            const pId = String(proc.pid || "");
                            return pName.includes(term) || pId.includes(term);
                        });
                        
                        if (filteredProcesses.length === 0) {
                            return (
                                <div className="flex flex-col items-center justify-center h-full text-slate-500 p-4 text-center">
                                    <span>No active processes match your search.</span>
                                </div>
                            );
                        }
                        
                        return (
                        <table className="w-full text-left text-sm table-fixed">
                            <thead className="sticky top-0 bg-slate-50 dark:bg-slate-900 border-b border-slate-200 dark:border-slate-800 text-slate-500">
                                <tr>
                                    <th className="px-4 py-2 font-medium">PID</th>
                                    <th className="px-4 py-2 font-medium">Process Name</th>
                                    <th className="px-4 py-2 font-medium text-right">Action</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                                {filteredProcesses.map((proc, idx) => (
                                    <tr key={idx} className="hover:bg-slate-50/50 dark:hover:bg-slate-900/30 transition-colors">
                                        <td className="px-4 py-3 text-xs text-slate-500">{proc.pid}</td>
                                        <td className="px-4 py-3 font-mono text-xs font-medium text-slate-800 dark:text-slate-200 truncate max-w-[150px]">
                                            {proc.name || proc.process_name || "Unknown Process"}
                                        </td>
                                        <td className="px-4 py-3 text-right">
                                            <button
                                                onClick={() => handleKillProcess(proc.pid)}
                                                disabled={killingPid === proc.pid}
                                                className="rounded border border-red-200 dark:border-red-900/50 bg-red-50 dark:bg-red-950/30 px-3 py-1 text-xs font-semibold uppercase tracking-wider text-red-600 dark:text-red-400 transition-colors hover:bg-red-100 dark:hover:bg-red-900/80 disabled:opacity-50"
                                            >
                                                {killingPid === proc.pid ? "Queued" : "Kill"}
                                            </button>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                        );
                    })()}
                </div>
            </div>

            {/* Flagged Processes Column */}
            <div className={`flex flex-col rounded-xl border border-red-200 dark:border-red-900/30 bg-white dark:bg-[#0f172a] shadow-sm ${isFullScreen ? 'h-full overflow-hidden' : 'h-[400px]'}`}>
                <div className="flex items-center justify-between border-b border-red-100 dark:border-red-900/50 px-4 py-3 bg-red-50/50 dark:bg-red-950/20 rounded-t-xl shrink-0">
                    <div className="flex items-center gap-2">
                        <AlertCircle className="h-4 w-4 text-red-500" />
                        <h3 className="font-semibold text-red-700 dark:text-red-400">System Alerts</h3>
                        <span className="ml-2 rounded-full bg-red-100 dark:bg-red-900/40 px-2 py-0.5 text-xs text-red-600 dark:text-red-400">
                            {flaggedLogs.length} Flagged
                        </span>
                    </div>
                </div>
                
                <div className="flex-1 overflow-auto p-4 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-transparent [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-red-200 dark:[&::-webkit-scrollbar-thumb]:bg-red-900">
                     {isLoading ? (
                        <div className="flex flex-col items-center justify-center h-full text-slate-500">
                            <Loader2 className="h-6 w-6 animate-spin mb-2" />
                            <span>Loading alerts...</span>
                        </div>
                    ) : !(flaggedLogs.length > 0 && flaggedLogs[0].processName) ? (
                        <div className="flex flex-col items-center justify-center h-full text-emerald-600 dark:text-emerald-500">
                            <span className="bg-emerald-50 dark:bg-emerald-950/30 px-4 py-2 rounded-full border border-emerald-200 dark:border-emerald-900/50 text-sm">
                                No restricted applications detected.
                            </span>
                        </div>
                    ) : (
                        <div className="space-y-3">
                            {flaggedLogs.map((log) => {
                                const parsedData = parseEventData(log.event_data);

                                // Your endpoint sends: { "message": "Flagged process detected: chrome.exe (PID: 1234)" }
                                // Extract name and PID from the message string, or fall back to other field names
                                const message = parsedData?.message || parsedData?.alert || parsedData?.reason || "";
                                
                                // Try to parse "process_name (PID: 1234)" pattern from the message
                                let processName = parsedData?.name || parsedData?.process_name || parsedData?.exe || parsedData?.executable;
                                let pid = parsedData?.pid;
                                let processPath = parsedData?.path || parsedData?.exe_path || parsedData?.full_path;

                                if (!processName && message) {
                                    // Pattern: "...detected: chrome.exe (PID: 1234)" or "...chrome.exe..."
                                    const pidMatch = message.match(/PID[:\s]+(\d+)/i);
                                    if (pidMatch) pid = parseInt(pidMatch[1]);

                                    // Extract process name — anything ending in .exe
                                    const exeMatch = message.match(/([\w\-. ]+\.exe)/i);
                                    if (exeMatch) {
                                        processName = exeMatch[1].trim();
                                    } else {
                                        // Fall back to showing the full message
                                        processName = message;
                                    }
                                }

                                return (
                                    <div key={log.id} className="p-3 rounded-lg border border-red-200 dark:border-red-900/50 bg-red-50 dark:bg-red-950/20">
                                        <div className="flex items-start justify-between mb-2">
                                            <span className="font-mono text-sm font-bold text-red-700 dark:text-red-400 break-all">
                                                {processName || message || "Unknown Application"}
                                            </span>
                                            {pid && (
                                                <button
                                                    onClick={() => handleKillProcess(pid)}
                                                    disabled={killingPid === pid}
                                                    className="ml-3 shrink-0 text-xs font-semibold bg-red-600 text-white px-2 py-1 rounded hover:bg-red-700 disabled:opacity-50"
                                                >
                                                    {killingPid === pid ? "..." : "Kill PID " + pid}
                                                </button>
                                            )}
                                        </div>
                                        {/* Show full message as context below the name */}
                                        {message && processName !== message && (
                                            <p className="text-xs text-slate-600 dark:text-slate-400 mb-1 break-words">
                                                {message}
                                            </p>
                                        )}
                                        {processPath && (
                                            <p className="text-xs text-slate-600 dark:text-slate-400 mb-1 break-all font-mono">
                                                Path: {processPath}
                                            </p>
                                        )}
                                        <p className="text-[10px] text-slate-500 dark:text-slate-500 mt-2 uppercase tracking-wide">
                                            Detected: {formatTime(log.timestamp)}
                                        </p>
                                    </div>
                                );
                            })}
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
}