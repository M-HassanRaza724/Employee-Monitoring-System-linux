import React, { useState, useEffect } from "react";
import { useLocation } from "react-router-dom";
import SystemOverview from "../components/SystemOverview";
import ActiveProcesses from "../components/ActiveProcesses";
import LogsTable from "../components/LogsTable";
import CommandTerminal from "../components/CommandTerminal";
import { Download, MonitorPlay, X, ImageIcon } from "lucide-react";
import { requestAgentScreenshot, downloadAgentReport, fetchLatestScreenshot } from "../services/api";

export default function EmployeeScreen() {
  const [fullScreenView, setFullScreenView] = useState(null);
  const [screenshotModal, setScreenshotModal] = useState(null);
  const [noScreenshotAlert, setNoScreenshotAlert] = useState(false);
  const [isTakingScreenshot, setIsTakingScreenshot] = useState(false);
  const [newScreenshotAvailable, setNewScreenshotAvailable] = useState(false);
  const { state } = useLocation();
  const initialUser = state?.selectedUser;
  const agentId = state?.selectedAgentId;

  useEffect(() => {
    if (fullScreenView) {
      document.body.style.overflow = 'hidden';
    } else {
      document.body.style.overflow = 'unset';
    }
    return () => {
      document.body.style.overflow = 'unset';
    };
  }, [fullScreenView]);

  const renderFullScreenComponent = () => {
    switch (fullScreenView) {
      case 'processes':
        return <ActiveProcesses agentId={agentId} isFullScreen={true} />;
      case 'logs':
      case 'usb':
      case 'browser':
      case 'feed':
        return <LogsTable agentId={agentId} isFullScreen={true} fullScreenView={fullScreenView} onFullScreen={setFullScreenView} />;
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

            <div className="flex gap-2">
              <button
                onClick={() => {
                  if (!agentId) return;
                  setIsTakingScreenshot(true);
                  requestAgentScreenshot(agentId);
                  setTimeout(() => {
                    setNewScreenshotAvailable(true);
                    setIsTakingScreenshot(false);
                  }, 15000);
                }}
                disabled={isTakingScreenshot}
                className="flex items-center gap-2 rounded-lg border border-red-200 dark:border-red-900/30 bg-red-50 dark:bg-red-950/20 px-5 py-2.5 text-sm font-semibold text-red-600 dark:text-red-400 shadow-sm transition-all hover:bg-red-100 dark:hover:bg-red-900/40 hover:border-red-300 dark:hover:border-red-500/50 hover:text-red-700 dark:hover:text-red-300 hover:shadow-[0_0_15px_rgba(239,68,68,0.15)] focus:outline-none focus:ring-2 focus:ring-red-500 focus:ring-offset-2 focus:ring-offset-slate-900 disabled:opacity-50"
              >
                <MonitorPlay className="h-4 w-4" />
                {isTakingScreenshot ? "Taking Screenshot (Wait 15s)..." : "Get Screenshot"}
              </button>
              
              <button
                onClick={async () => {
                  if (!agentId) return;
                  setNewScreenshotAvailable(false);
                  const res = await fetchLatestScreenshot(agentId);
                  if (res) {
                    const url = typeof res === 'string' ? res : (res.url || res.file_path || res.screenshot_url);
                    if (url) {
                      const baseURL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
                      setScreenshotModal(url.startsWith('http') ? url : `${baseURL}${url.startsWith('/') ? '' : '/'}${url}`);
                    }
                  } else {
                    setNoScreenshotAlert(true);
                  }
                }}
                className="relative flex items-center gap-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 px-5 py-2.5 text-sm font-semibold text-slate-700 dark:text-slate-200 shadow-sm transition-all hover:bg-slate-50 dark:hover:bg-slate-700 hover:border-slate-300 dark:hover:border-slate-600 focus:outline-none focus:ring-2 focus:ring-slate-500 focus:ring-offset-2 focus:ring-offset-slate-900"
              >
                {newScreenshotAvailable && (
                  <span className="absolute -top-1 -right-1 flex h-3 w-3">
                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
                    <span className="relative inline-flex rounded-full h-3 w-3 bg-red-500"></span>
                  </span>
                )}
                <ImageIcon className="h-4 w-4" />
                View
              </button>
            </div>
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
            <CommandTerminal agentId={agentId} isFullScreen={fullScreenView === 'terminal'} onFullScreen={() => setFullScreenView(fullScreenView === 'terminal' ? null : 'terminal')} />
          </div>
        </section>

        {/* Bottom Section */}
        <section className="flex flex-col">
          <LogsTable agentId={agentId} onFullScreen={setFullScreenView} fullScreenView={fullScreenView} />
        </section>
      </div>

      {/* No Screenshot Custom Alert Modal */}
      {noScreenshotAlert && (
        <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm">
          <div className="relative w-full max-w-sm rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-2xl flex flex-col items-center text-center">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 dark:bg-slate-800 text-slate-500">
              <ImageIcon className="h-6 w-6" />
            </div>
            <h3 className="mb-2 text-lg font-bold text-slate-900 dark:text-white">No Screenshot Found</h3>
            <p className="mb-6 text-sm text-slate-500 dark:text-slate-400">
              There is no recent screenshot available for this agent. Click the "Get Screenshot" button to capture one.
            </p>
            <button
              onClick={() => setNoScreenshotAlert(false)}
              className="w-full rounded-lg bg-slate-900 dark:bg-slate-700 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-slate-800 dark:hover:bg-slate-600 focus:outline-none focus:ring-2 focus:ring-slate-500 focus:ring-offset-2 transition-colors"
            >
              Close
            </button>
          </div>
        </div>
      )}

      {/* Screenshot Modal Overlay */}
      {screenshotModal && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/90 p-4 backdrop-blur-sm">
          <div className="relative max-w-5xl w-full flex flex-col items-center">
            <button
              onClick={() => setScreenshotModal(null)}
              className="absolute -top-12 right-0 flex h-10 w-10 items-center justify-center rounded-full bg-white dark:bg-slate-800 text-slate-500 dark:text-slate-400 hover:bg-red-50 dark:hover:bg-red-900/80 hover:text-red-600 dark:hover:text-red-300 border border-slate-200 dark:border-slate-700 transition-all shadow-xl"
              aria-label="Close Screenshot"
            >
              <X className="h-5 w-5" />
            </button>
            <img 
              src={`${screenshotModal}?t=${Date.now()}`} 
              alt="Latest Screenshot" 
              className="max-h-[85vh] object-contain rounded-xl border border-slate-700 shadow-2xl" 
            />
          </div>
        </div>
      )}

      {/* Full Screen Modal Overlay */}
      {fullScreenView && fullScreenView !== 'terminal' && (
        <div 
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-6 backdrop-blur-sm"
          onClick={(e) => e.target === e.currentTarget && setFullScreenView(null)}
        >
          <div className="relative w-full h-full max-w-5xl max-h-[90vh] flex flex-col">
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
