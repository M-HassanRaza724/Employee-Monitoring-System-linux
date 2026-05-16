import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Users, WifiOff, Wifi, AlertTriangle, X } from 'lucide-react';

const stats = [
  { label: "Total Users", value: "14", icon: Users, colorClass: "text-blue-400" },
  { label: "Offline", value: "3", icon: WifiOff, colorClass: "text-slate-400" },
  { label: "Online", value: "11", icon: Wifi, colorClass: "text-emerald-400" },
  { label: "Flagged Processes", value: "2", icon: AlertTriangle, colorClass: "text-red-500" }
];

const dummySystems = [
  { id: 1, username: "jdoe_admin", os: "Windows 11 Pro", status: "Online" },
  { id: 2, username: "bsmith_dev", os: "Ubuntu 22.04 LTS", status: "Online" },
  { id: 3, username: "asmith_hr", os: "Windows 10 Enterprise", status: "Offline" },
  { id: 4, username: "mjohnson_sales", os: "macOS Sonoma", status: "Online" }
];

const globalFlaggedProcesses = [
  { id: 1, username: "bsmith_dev", processName: "AnyDesk.exe", memoryUsage: "112 MB" },
  { id: 2, username: "jdoe_admin", processName: "miner.exe", memoryUsage: "840 MB" },
  { id: 3, username: "asmith_hr", processName: "unknown_script.ps1", memoryUsage: "14 MB" }
];

function SystemRow({ system, onClick }) {
  const isOnline = system.status === "Online";

  return (
    <div
      onClick={onClick}
      className="flex items-center justify-between bg-white dark:bg-[#0f172a] border border-slate-200 dark:border-slate-800 rounded-lg p-4 mb-2 hover:bg-slate-100 dark:hover:bg-slate-800/50 transition-colors cursor-pointer"
    >
      <div className="flex-1 font-semibold text-slate-900 dark:text-slate-200">
        {system.username}
      </div>
      <div className="flex-1 text-slate-400 text-sm">
        {system.os}
      </div>
      <div className="flex-1 flex items-center justify-end gap-2">
        <span className="text-sm font-medium text-slate-600 dark:text-slate-300">{system.status}</span>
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
  const [isFlaggedModalOpen, setIsFlaggedModalOpen] = useState(false);

  return (
    <div className="flex flex-col gap-8">
      {/* Page Title */}
      <div>
        <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100">Dashboard</h1>
        <p className="text-sm text-slate-400 mt-1">Enterprise Fleet Overview</p>
      </div>

      {/* Stats Overview Row */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        {stats.map((stat, idx) => {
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
              <div className={`text-4xl font-bold ${stat.colorClass}`}>
                {stat.value}
              </div>
            </div>
          );
        })}
      </div>

      {/* Monitored Systems List */}
      <div>
        <div className="mb-4">
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-200">Monitored Systems</h2>
          <p className="text-sm text-slate-500">Live status of active endpoint agents</p>
        </div>

        <div className="flex flex-col">
          {/* List Header (Optional but good for UX) */}
          <div className="flex items-center justify-between px-4 py-2 mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
            <div className="flex-1">Username</div>
            <div className="flex-1">OS</div>
            <div className="flex-1 text-right">Status</div>
          </div>

          {/* List Rows */}
          {dummySystems.map((system) => (
            <SystemRow
              key={system.id}
              system={system}
              onClick={() => navigate('/employees', { state: { selectedUser: system.username } })}
            />
          ))}
        </div>
      </div>

      {/* Flagged Processes Modal */}
      {isFlaggedModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-6 backdrop-blur-sm">
          <div className="relative w-full max-w-4xl flex flex-col rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] shadow-2xl">
            {/* Header */}
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 p-5">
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
            <div className="p-5 overflow-x-auto">
              <table className="w-full text-left text-sm text-slate-400">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Username</th>
                    <th className="px-4 py-3">Process Name</th>
                    <th className="px-4 py-3">Memory Usage</th>
                    <th className="px-4 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800/50">
                  {globalFlaggedProcesses.map((proc) => (
                    <tr key={proc.id} className="transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/30">
                      <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-900 dark:text-slate-300">{proc.username}</td>
                      <td className="whitespace-nowrap px-4 py-3 text-red-600 dark:text-red-400 font-mono">{proc.processName}</td>
                      <td className="whitespace-nowrap px-4 py-3 text-slate-600 dark:text-slate-400">{proc.memoryUsage}</td>
                      <td className="whitespace-nowrap px-4 py-3 text-right">
                        <button className="rounded-md border border-red-200 dark:border-red-900/50 bg-red-50 dark:bg-red-950/30 px-3 py-1.5 text-xs font-semibold uppercase tracking-wider text-red-600 dark:text-red-400 transition-all hover:bg-red-100 dark:hover:bg-red-900/50 hover:text-red-700 dark:hover:text-red-200 hover:shadow-[0_0_10px_rgba(239,68,68,0.2)]">
                          Kill Process
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
