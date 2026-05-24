import React, { useState, useEffect } from 'react';
import { useNavigate, useOutletContext } from 'react-router-dom';
import { Users, WifiOff, Wifi, AlertTriangle, X, Loader2, AlertCircle } from 'lucide-react';
import { fetchGlobalStats, fetchMonitoredAgents, fetchGlobalFlaggedProcesses, killProcess } from '../services/api';

function SystemRow({ system, onClick }) {
  // last_seen comes from the API as a naive ISO string (SQLite stores without tz).
  // We append 'Z' so the browser interprets it as UTC, not local time.
  const cutoff = new Date(Date.now() - 25 * 1000); // 25 seconds ago
  let isOnline = false;
  if (system.last_seen) {
    const raw = system.last_seen;
    const normalized = /[Zz]|[+-]\d{2}:\d{2}$/.test(raw) ? raw : raw + 'Z';
    const lastSeenDate = new Date(normalized);
    isOnline = !Number.isNaN(lastSeenDate.getTime()) && lastSeenDate >= cutoff;
  }
  const statusStr = isOnline ? "Online" : "Offline";

  return (
    <div
      onClick={onClick}
      className="flex items-center justify-between bg-white dark:bg-[#0f172a] border border-slate-200 dark:border-slate-800 rounded-lg p-4 mb-2 hover:bg-slate-100 dark:hover:bg-slate-800/50 transition-colors cursor-pointer"
    >
      <div className="flex-1 font-semibold text-slate-900 dark:text-slate-200">
        {system.hostname || "Unknown Host"}
      </div>
      <div className="flex-1 text-slate-400 dark:text-slate-500 text-sm font-mono">
        {system.ip_address || "—"}
      </div>
      <div className="flex-1 flex items-center justify-end gap-2">
        <span className={`text-sm font-medium ${isOnline ? 'text-emerald-500' : 'text-slate-400 dark:text-slate-500'}`}>
          {statusStr}
        </span>
        <span className="relative flex h-3 w-3">
          {isOnline && (
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
          )}
          <span className={`relative inline-flex rounded-full h-3 w-3 ${isOnline ? 'bg-emerald-500' : 'bg-slate-500'}`}></span>
        </span>
      </div>
    </div>
  );
}

export default function Dashboard() {
  const navigate = useNavigate();
  const { searchQuery } = useOutletContext() || { searchQuery: "" };
  const [isFlaggedModalOpen, setIsFlaggedModalOpen] = useState(false);

  const [globalStats, setGlobalStats] = useState(null);
  const [agents, setAgents] = useState([]);
  const [flaggedProcesses, setFlaggedProcesses] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [hasError, setHasError] = useState(false);
  const [killingPid, setKillingPid] = useState(null);

  useEffect(() => {
    let isMounted = true;

    const fetchData = async () => {
      try {
        const [statsData, agentsData] = await Promise.all([
          fetchGlobalStats(),
          fetchMonitoredAgents()
        ]);

        if (isMounted) {
          setGlobalStats(statsData);
          setAgents(Array.isArray(agentsData) ? agentsData : []);
          setHasError(false);
          setIsLoading(false);
        }
      } catch (error) {
        if (isMounted) {
          setHasError(true);
          setIsLoading(false);
        }
      }
    };

    fetchData();
    const intervalId = setInterval(fetchData, 5000); // Poll dashboard data every 5 seconds

    return () => {
      isMounted = false;
      clearInterval(intervalId);
    };
  }, []);

  // Poll flagged processes only when the modal is actually open
  useEffect(() => {
    let isMounted = true;
    let intervalId;

    if (isFlaggedModalOpen) {
      const getFlagged = async () => {
        try {
          const data = await fetchGlobalFlaggedProcesses();
          if (isMounted) {
            setFlaggedProcesses(Array.isArray(data) ? data : []);
          }
        } catch (e) {
          // This endpoint is marked as a gap, it may 404 until implemented
          if (isMounted) setFlaggedProcesses([]);
        }
      };

      getFlagged();
      intervalId = setInterval(getFlagged, 3000);
    }

    return () => {
      isMounted = false;
      if (intervalId) clearInterval(intervalId);
    };
  }, [isFlaggedModalOpen]);

  const handleKillProcess = async (pid, agentId = null) => {
    if (!pid) return;
    try {
      setKillingPid(pid);
      await killProcess(pid, agentId);
      setFlaggedProcesses((prev) => prev.filter((p) => p.pid !== pid));
    } catch (error) {
      console.error("Failed to kill global process", error);
    } finally {
      setKillingPid(null);
    }
  };

  const statCards = [
    { label: "Total Users", value: isLoading ? "..." : (hasError ? "Err" : (globalStats?.total_employees ?? 0)), icon: Users, colorClass: "text-blue-400" },
    { label: "Offline", value: isLoading ? "..." : (hasError ? "Err" : (globalStats?.offline_count ?? 0)), icon: WifiOff, colorClass: "text-slate-400" },
    { label: "Online", value: isLoading ? "..." : (hasError ? "Err" : (globalStats?.online_count ?? 0)), icon: Wifi, colorClass: "text-emerald-400" },
    { label: "Flagged Processes", value: isLoading ? "..." : (hasError ? "Err" : (globalStats?.total_flagged_processes ?? 0)), icon: AlertTriangle, colorClass: "text-red-500" }
  ];

  return (
    <div className="flex flex-col gap-8">
      {/* Page Title */}
      <div>
        <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100">Dashboard</h1>
        <p className="text-sm text-slate-400 mt-1">Enterprise Fleet Overview</p>
      </div>

      {/* Stats Overview Row */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        {statCards.map((stat, idx) => {
          const Icon = stat.icon;
          const isFlagged = stat.label === "Flagged Processes";
          return (
            <div
              key={idx}
              onClick={isFlagged ? () => setIsFlaggedModalOpen(true) : undefined}
              className={`flex flex-col p-5 border border-slate-200 dark:border-slate-800 rounded-xl shadow-sm ${isFlagged
                  ? 'bg-white dark:bg-[#0f172a] cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800/50 transition-colors'
                  : 'bg-white dark:bg-[#0f172a]'
                }`}
            >
              <div className="flex items-center justify-between mb-4">
                <span className="text-sm font-semibold uppercase tracking-wider text-slate-500">{stat.label}</span>
                <Icon className={`h-5 w-5 ${stat.colorClass}`} />
              </div>
              <div className={`text-4xl font-bold flex items-center ${stat.colorClass}`}>
                {isLoading && !hasError && <Loader2 className="mr-2 h-6 w-6 animate-spin" />}
                {hasError && <AlertCircle className="mr-2 h-6 w-6 text-red-500" />}
                {!isLoading && !hasError && stat.value}
              </div>
            </div>
          );
        })}
      </div>

      {/* Monitored Systems List */}
      <div>
        <div className="flex items-center justify-between mb-4">
          <div>
            <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-200">Monitored Systems</h2>
            <p className="text-sm text-slate-500">Live status of active endpoint agents</p>
          </div>
          <button
            onClick={() => {
              // We will just invoke window.print() or download PDF if implemented globally
              alert("Global Report Generation triggered!");
            }}
            className="flex items-center gap-2 rounded-lg border border-cyan-200 dark:border-cyan-900/30 bg-cyan-50 dark:bg-cyan-950/20 px-4 py-2 text-sm font-semibold text-cyan-600 dark:text-cyan-400 shadow-sm transition-all hover:bg-cyan-100 dark:hover:bg-cyan-900/40 hover:text-cyan-700 dark:hover:text-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-500"
          >
            <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
              <path strokeLinecap="round" strokeLinejoin="round" d="M3 7h7l2 2h9v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z" />
            </svg>
            Generate Report
          </button>
        </div>

        <div className="flex flex-col">
          <div className="flex items-center justify-between px-4 py-2 mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
            <div className="flex-1">Hostname</div>
            <div className="flex-1">IP Address</div>
            <div className="flex-1 text-right">Status</div>
          </div>

          {isLoading ? (
            <div className="flex flex-col items-center justify-center p-8 text-slate-500">
              <Loader2 className="h-8 w-8 animate-spin text-cyan-500 mb-2" />
              <p>Scanning network for agents...</p>
            </div>
          ) : hasError ? (
            <div className="flex flex-col items-center justify-center p-8 text-red-400">
              <AlertCircle className="h-8 w-8 mb-2" />
              <p>Failed to retrieve network status.</p>
            </div>
          ) : agents.length === 0 ? (
            <div className="p-8 text-center text-slate-500">No agents are currently registered on the network.</div>
          ) : (() => {
            const filteredAgents = agents.filter(agent => 
              (agent.hostname && agent.hostname.toLowerCase().includes(searchQuery.toLowerCase())) ||
              (agent.ip_address && agent.ip_address.toLowerCase().includes(searchQuery.toLowerCase()))
            );
            
            if (filteredAgents.length === 0) {
              return <div className="p-8 text-center text-slate-500">No agents match your search.</div>;
            }

            return filteredAgents.map((system) => (
              <SystemRow
                key={system.id}
                system={system}
                onClick={() => navigate('/employee-details', { state: { selectedAgentId: system.id, selectedUser: system.hostname || system.ip_address } })}
              />
            ));
          })()}
        </div>
      </div>

      {/* Flagged Processes Modal */}
      {isFlaggedModalOpen && (
        <div className="fixed inset-0 z-50 pointer-events-auto flex items-center justify-center bg-black/80 p-6 backdrop-blur-sm">
          <div className="relative w-full max-w-4xl flex flex-col rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] shadow-2xl">
            {/* Header */}
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 p-5 shrink-0">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.3em] text-red-500">System Alerts</p>
                <h2 className="mt-1 text-xl font-bold text-slate-900 dark:text-slate-100">Global Flagged Processes</h2>
              </div>
              <button
                onClick={() => setIsFlaggedModalOpen(false)}
                className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-500 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-slate-200 transition-colors"
                aria-label="Close Modal"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {/* Content Table */}
            <div className="p-5 overflow-y-auto max-h-[60vh]">
              <table className="w-full text-left text-sm text-slate-400">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Agent</th>
                    <th className="px-4 py-3">Process Name</th>
                    <th className="px-4 py-3">Memory Usage</th>
                    <th className="px-4 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800/50">
                  {flaggedProcesses.length === 0 ? (
                    <tr>
                      <td colSpan="4" className="px-4 py-6 text-center text-slate-500">
                        {/* Note: The backend endpoint for flagged processes is pending implementation */}
                        No globally flagged processes active at this time. (Awaiting backend support)
                      </td>
                    </tr>
                  ) : (
                    flaggedProcesses.map((proc) => (
                      <tr key={proc.pid || proc.id} className="transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/30">
                        <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-900 dark:text-slate-300">{proc.username || proc.agent_id || "Unknown"}</td>
                        <td className="whitespace-nowrap px-4 py-3 text-red-600 dark:text-red-400 font-mono">{proc.processName || proc.process_name}</td>
                        <td className="whitespace-nowrap px-4 py-3 text-slate-600 dark:text-slate-400">{proc.memoryUsage || proc.memory_usage || "Unknown"}</td>
                        <td className="whitespace-nowrap px-4 py-3 text-right">
                          <button
                            onClick={() => handleKillProcess(proc.pid || proc.id, proc.agent_id || proc.agentId)}
                            disabled={killingPid === (proc.pid || proc.id)}
                            className="rounded-md border border-red-200 dark:border-red-900/50 bg-red-50 dark:bg-red-950/30 px-3 py-1.5 text-xs font-semibold uppercase tracking-wider text-red-600 dark:text-red-400 transition-all hover:bg-red-100 dark:hover:bg-red-900/50 hover:text-red-700 dark:hover:text-red-200 hover:shadow-[0_0_10px_rgba(239,68,68,0.2)] disabled:opacity-50"
                          >
                            {killingPid === (proc.pid || proc.id) ? "Killing..." : "Kill Process"}
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}