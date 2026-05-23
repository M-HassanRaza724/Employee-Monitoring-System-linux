import React, { useState } from "react";
import { useLocation } from "react-router-dom";
import SystemOverview from "../components/SystemOverview";
import ActiveProcesses from "../components/ActiveProcesses";
import LogsTable from "../components/LogsTable";
import CommandTerminal from "../components/CommandTerminal";
import { Download, MonitorPlay, X } from "lucide-react";
import { requestAgentScreenshot, downloadAgentReport } from "../services/api";

export default function EmployeeScreen() {
  const [fullScreenView, setFullScreenView] = useState(null);
  const { state } = useLocation();
  const initialUser = state?.selectedUser;
  const agentId = state?.selectedAgentId;

  const renderFullScreenComponent = () => {
    switch (fullScreenView) {
      case 'processes':
        return <ActiveProcesses agentId={agentId} isFullScreen={true} />;
      case 'terminal':
        return <CommandTerminal isFullScreen={true} />;
      case 'logs':
        return <LogsTable agentId={agentId} isFullScreen={true} />;
      default:
        return null;
    }
  };

  return (
    <div className="relative">
      <div className="flex flex-col gap-8">
        {/* Top Section */}
        <section className="flex flex-col gap-5">
          <SystemOverview systemName={initialUser} agentId={agentId} />

          {/* Action Buttons */}
          <div className="flex items-center gap-4">
            <button
              onClick={async () => {
                if (!agentId) return;
                const blob = await downloadAgentReport(agentId);
                if (blob) {
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement('a');
                  a.href = url;
                  a.download = `Security_Report_${String(agentId).slice(0,8)}.pdf`;
                  document.body.appendChild(a);
                  a.click();
                  a.remove();
                  URL.revokeObjectURL(url);
                }
              }}
              className="flex items-center gap-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800/50 px-5 py-2.5 text-sm font-semibold text-slate-900 dark:text-slate-200 shadow-sm transition-all hover:bg-slate-50 dark:hover:bg-slate-700 hover:border-cyan-500/50 hover:text-cyan-600 dark:hover:text-cyan-400 hover:shadow-[0_0_15px_rgba(6,182,212,0.15)] focus:outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-2 focus:ring-offset-slate-900"
            >
              <Download className="h-4 w-4" />
              Generate Report
            </button>

            <button
              onClick={async () => {
                if (!agentId) return;
                await requestAgentScreenshot(agentId);
              }}
              className="flex items-center gap-2 rounded-lg border border-red-200 dark:border-red-900/30 bg-red-50 dark:bg-red-950/20 px-5 py-2.5 text-sm font-semibold text-red-600 dark:text-red-400 shadow-sm transition-all hover:bg-red-100 dark:hover:bg-red-900/40 hover:border-red-300 dark:hover:border-red-500/50 hover:text-red-700 dark:hover:text-red-300 hover:shadow-[0_0_15px_rgba(239,68,68,0.15)] focus:outline-none focus:ring-2 focus:ring-red-500 focus:ring-offset-2 focus:ring-offset-slate-900"
            >
              <MonitorPlay className="h-4 w-4" />
              Get Screenshot
            </button>
          </div>
        </section>

        {/* Middle Section (2 Columns) */}
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {/* Left Column */}
          <div className="flex flex-col min-w-0">
            <ActiveProcesses agentId={agentId} onFullScreen={() => setFullScreenView('processes')} />
          </div>

          {/* Right Column (Command Terminal) */}
          <div className="flex flex-col min-w-0">
            <CommandTerminal agentId={agentId} onFullScreen={() => setFullScreenView('terminal')} />
          </div>
        </section>

        {/* Bottom Section */}
        <section className="flex flex-col">
          <LogsTable agentId={agentId} onFullScreen={() => setFullScreenView('logs')} />
        </section>
      </div>

      {/* Full Screen Modal Overlay */}
      {fullScreenView && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-6 backdrop-blur-sm">
          <div className="relative w-full h-full max-w-7xl max-h-[90vh] flex flex-col">
            <button
              onClick={() => setFullScreenView(null)}
              className="absolute -top-4 -right-4 z-50 flex h-10 w-10 items-center justify-center rounded-full bg-white dark:bg-slate-800 text-slate-500 dark:text-slate-400 hover:bg-red-50 dark:hover:bg-red-900/80 hover:text-red-600 dark:hover:text-red-300 border border-slate-200 dark:border-slate-700 hover:border-red-200 dark:hover:border-red-500 transition-all shadow-xl"
              aria-label="Close Full Screen"
            >
              <X className="h-5 w-5" />
            </button>
            <div className="flex-1 w-full h-full">
              {renderFullScreenComponent()}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
