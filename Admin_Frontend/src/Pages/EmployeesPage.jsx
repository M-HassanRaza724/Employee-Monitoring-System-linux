import React, { useState, useEffect } from 'react';
import { useNavigate, useOutletContext } from 'react-router-dom';
import { Loader2, AlertCircle } from 'lucide-react';
import { fetchMonitoredAgents } from '../services/api';

function SystemRow({ system, onClick }) {
  const cutoff = new Date(Date.now() - 25 * 1000);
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

export default function EmployeesPage() {
  const navigate = useNavigate();
  // Read the shared search query from the header (via MainLayout outlet context)
  const { searchQuery } = useOutletContext() || { searchQuery: "" };
  const [agents, setAgents] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [hasError, setHasError] = useState(false);

  useEffect(() => {
    let isMounted = true;

    const fetchData = async () => {
      try {
        const agentsData = await fetchMonitoredAgents();
        if (isMounted) {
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
    const intervalId = setInterval(fetchData, 5000);

    return () => {
      isMounted = false;
      clearInterval(intervalId);
    };
  }, []);

  return (
    <div className="flex-1 overflow-y-auto bg-slate-50 dark:bg-[#090e17] p-6 lg:p-8">
      {/* Page Title */}
      <div className="mb-8">
        <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-600 dark:text-cyan-400">
          Network Directory
        </p>
        <h1 className="mt-1 text-3xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
          Employees
        </h1>
        <p className="mt-2 text-slate-500 dark:text-slate-400">
          View all connected agent endpoints and their current status.
        </p>
      </div>

      <div className="flex flex-col">
        <div className="flex items-center justify-between px-4 py-2 mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
          <div className="flex-1">Hostname</div>
          <div className="flex-1">IP Address</div>
          <div className="flex-1 text-right">Status</div>
        </div>

        {isLoading ? (
          <div className="flex flex-col items-center justify-center p-12 text-slate-500">
            <Loader2 className="h-8 w-8 animate-spin text-cyan-500 mb-2" />
            <p>Scanning network for agents...</p>
          </div>
        ) : hasError ? (
          <div className="flex flex-col items-center justify-center p-12 text-red-400">
            <AlertCircle className="h-8 w-8 mb-2" />
            <p>Failed to retrieve network status.</p>
          </div>
        ) : agents.length === 0 ? (
          <div className="p-12 text-center text-slate-500">No agents are currently registered on the network.</div>
        ) : (() => {
          const filteredAgents = agents.filter(agent =>
            (agent.hostname && agent.hostname.toLowerCase().includes(searchQuery.toLowerCase())) ||
            (agent.ip_address && agent.ip_address.toLowerCase().includes(searchQuery.toLowerCase()))
          );

          if (filteredAgents.length === 0) {
            return <div className="p-12 text-center text-slate-500">No agents match your search.</div>;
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
  );
}
