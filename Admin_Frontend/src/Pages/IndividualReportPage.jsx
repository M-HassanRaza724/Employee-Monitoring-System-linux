import React, { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Shield, AlertTriangle, CheckCircle2, FileText, ArrowLeft, Terminal, HardDrive, Monitor, Server, Globe, ClipboardList } from 'lucide-react';
import { fetchMonitoredAgents, fetchAgentLogs, downloadAgentReport } from '../services/api';

export default function IndividualReportPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  
  const [agent, setAgent] = useState(null);
  const [logs, setLogs] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isDownloading, setIsDownloading] = useState(false);

  useEffect(() => {
    const fetchData = async () => {
      try {
        const [agentsData, logsData] = await Promise.all([
          fetchMonitoredAgents(),
          fetchAgentLogs(id)
        ]);
        
        const foundAgent = Array.isArray(agentsData) ? agentsData.find(a => a.id === id) : null;
        setAgent(foundAgent);
        setLogs(Array.isArray(logsData) ? logsData : []);
      } catch (err) {
        console.error("Failed to fetch individual report data", err);
      } finally {
        setIsLoading(false);
      }
    };
    fetchData();
  }, [id]);

  const handleDownload = () => {
    const originalTitle = document.title;
    document.title = `Security_Report_${agent?.hostname || id}`;
    window.print();
    document.title = originalTitle;
  };

  if (isLoading) {
    return (
      <div className="flex h-screen items-center justify-center bg-[#0f172a]">
        <div className="text-cyan-500 animate-pulse font-mono tracking-widest uppercase">
          Compiling Individual Intelligence Report...
        </div>
      </div>
    );
  }

  if (!agent) {
    return (
      <div className="flex h-screen flex-col items-center justify-center bg-[#0f172a] text-slate-400">
        <AlertTriangle className="h-12 w-12 text-red-500 mb-4" />
        <h2 className="text-xl font-mono uppercase">Agent Not Found</h2>
        <button onClick={() => navigate('/employees')} className="mt-6 text-cyan-500 hover:underline">
          Return to Dashboard
        </button>
      </div>
    );
  }

  // Calculate specific metrics
  // Extract flagged processes safely and deduplicate by PID to avoid hundreds of spam entries
  const rawFlagged = logs.filter(l => String(l.event_type).toLowerCase().includes('flagged'));
  const seenPids = new Set();
  const flaggedLogs = rawFlagged.filter(log => {
    let pid = null;
    try {
      const data = JSON.parse(log.event_data);
      pid = data.pid;
    } catch {}
    if (pid && seenPids.has(pid)) return false;
    if (pid) seenPids.add(pid);
    return true;
  });

  const errorLogs = logs.filter(l => String(l.event_type).toLowerCase().includes('error'));
  
  // Health Score Logic (Start at 100, subtract 5 for every flag, 2 for every error)
  const penalty = (flaggedLogs.length * 5) + (errorLogs.length * 2);
  const healthScore = Math.max(0, 100 - penalty);
  
  // Extract Active Windows
  const activeWindowLogs = logs.filter(l => String(l.event_type).toLowerCase().includes('window'));
  
  // Extract Browser History
  const browserLogs = logs.filter(l => String(l.event_type).toLowerCase().includes('browser'));

  // Extract Clipboard History
  const clipboardLogs = logs.filter(l => String(l.event_type).toLowerCase().includes('clipboard'));
  
  // Extract USB Events
  const usbLogs = logs.filter(l => String(l.event_type).toLowerCase().includes('usb'));
  
  // Get latest drives if available
  let latestDrives = null;
  if (usbLogs.length > 0) {
    try {
      const data = JSON.parse(usbLogs[0].event_data);
      if (data.all_drives) {
        latestDrives = data.all_drives;
      }
    } catch {}
  }
  
  const systemPosture = healthScore >= 90 ? 'SECURE' : healthScore >= 70 ? 'ELEVATED RISK' : 'CRITICAL RISK';
  const postureColor = 
    systemPosture === 'SECURE' ? 'text-emerald-500 border-emerald-500/30 bg-emerald-500/10' : 
    systemPosture === 'ELEVATED RISK' ? 'text-amber-500 border-amber-500/30 bg-amber-500/10' :
    'text-red-500 border-red-500/30 bg-red-500/10';

  return (
    <div className="min-h-screen bg-[#0f172a] text-slate-200 p-8 font-sans">
      
      {/* Top Actions */}
      <div className="mb-8 flex justify-between items-center">
        <button 
          onClick={() => navigate(-1)}
          className="flex items-center gap-2 text-slate-400 hover:text-cyan-400 transition-colors font-mono text-sm uppercase"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Dashboard
        </button>
        
        <button 
          onClick={handleDownload}
          disabled={isDownloading}
          className="flex items-center gap-2 rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-cyan-500 focus:ring-2 focus:ring-cyan-500 focus:outline-none disabled:opacity-50"
        >
          <FileText className="h-4 w-4" />
          {isDownloading ? "Generating PDF..." : "Download PDF"}
        </button>
      </div>

      <div className="max-w-5xl mx-auto">
        {/* Report Header */}
        <div className="border-b-2 border-slate-800 pb-6 mb-8 flex items-end justify-between">
          <div>
            <h1 className="text-3xl font-bold tracking-widest text-emerald-400 drop-shadow-[0_0_8px_rgba(16,185,129,0.5)]">
              OMNIGUARD
            </h1>
            <h2 className="mt-2 text-lg font-mono text-slate-400 uppercase tracking-widest">
              Endpoint Intelligence Report
            </h2>
          </div>
          <div className="text-right font-mono text-sm text-slate-500">
            <p className="text-cyan-500 font-bold mb-1">TARGET: {agent.hostname}</p>
            <p>ID: {agent.id.substring(0,8)}</p>
            <p>IP: {agent.ip_address}</p>
          </div>
        </div>

        {/* Executive Summary & Containers */}
        <section className="mb-12">
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            
            {/* Left Column: Health & Drives */}
            <div className="flex flex-col gap-6 lg:col-span-1">
              {/* Health Score */}
              <div className={`p-6 rounded-xl border ${postureColor} flex flex-col justify-center h-48 relative overflow-hidden`}>
                <div className="relative z-10">
                  <p className="text-xs font-mono uppercase opacity-70">Endpoint Health Score</p>
                  <p className="text-5xl font-bold tracking-wider mt-2">{healthScore}%</p>
                  <p className="text-sm font-mono mt-1 opacity-80">{systemPosture}</p>
                </div>
                {systemPosture === 'SECURE' ? (
                  <Shield className="absolute -right-4 -bottom-4 h-32 w-32 opacity-10" />
                ) : (
                  <AlertTriangle className="absolute -right-4 -bottom-4 h-32 w-32 opacity-10" />
                )}
              </div>

              {/* System Drives */}
              <div className="p-5 rounded-xl border border-slate-800 bg-[#1e293b] flex-1">
                <h3 className="text-xs font-bold uppercase tracking-[0.2em] text-slate-400 mb-4 flex items-center gap-2">
                  <HardDrive className="h-4 w-4 text-cyan-500" />
                  Mounted Drives
                </h3>
                {latestDrives ? (
                  <div className="grid grid-cols-2 gap-2">
                    {Object.entries(latestDrives).map(([drive, typeCode]) => (
                      <div key={drive} className="flex items-center gap-3 p-2 bg-slate-800/50 rounded-lg border border-slate-700/50">
                        <Server className="h-5 w-5 text-slate-400" />
                        <div>
                          <p className="font-bold text-slate-200">{drive}</p>
                          <p className="text-[10px] text-slate-500 uppercase">{typeCode === 2 ? 'Removable' : typeCode === 3 ? 'Local Disk' : 'Network'}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-sm font-mono text-slate-500 text-center py-4">No drive data available</div>
                )}
              </div>
            </div>

            {/* Middle Column: Active Windows */}
            <div className="flex flex-col gap-6 lg:col-span-1">
              <div className="p-5 rounded-xl border border-slate-800 bg-[#1e293b] h-full flex flex-col">
                <h3 className="text-xs font-bold uppercase tracking-[0.2em] text-slate-400 mb-4 flex items-center gap-2">
                  <Monitor className="h-4 w-4 text-blue-400" />
                  Window History
                </h3>
                <div className="flex-1 space-y-3">
                  {activeWindowLogs.length > 0 ? activeWindowLogs.slice(0, 5).map((log, i) => {
                    let windowName = "";
                    try {
                      windowName = JSON.parse(log.event_data).active_window || log.event_data;
                    } catch {
                      windowName = log.event_data;
                    }
                    return (
                      <div key={i} className="flex gap-3 text-sm">
                        <div className="flex flex-col items-center mt-1">
                          <div className={`h-2 w-2 rounded-full ${i === 0 ? 'bg-blue-500 shadow-[0_0_8px_rgba(59,130,246,0.8)]' : 'bg-slate-600'}`}></div>
                          {i !== Math.min(activeWindowLogs.length, 5) - 1 && <div className="w-px h-full bg-slate-700 my-1"></div>}
                        </div>
                        <div className="pb-2">
                          <p className="text-xs font-mono text-slate-500">{new Date(log.timestamp + 'Z').toLocaleTimeString()}</p>
                          <p className={`mt-0.5 line-clamp-2 leading-relaxed ${i === 0 ? 'text-blue-100 font-medium' : 'text-slate-400'}`}>
                            {windowName}
                          </p>
                        </div>
                      </div>
                    );
                  }) : (
                    <div className="text-sm font-mono text-slate-500 text-center py-8">No window history tracked</div>
                  )}
                </div>
              </div>
            </div>

            {/* Right Column: Flagged Processes */}
            <div className="flex flex-col gap-6 lg:col-span-1">
              <div className="p-5 rounded-xl border border-slate-800 bg-[#1e293b] h-full flex flex-col">
                <div className="flex justify-between items-center mb-4">
                  <h3 className="text-xs font-bold uppercase tracking-[0.2em] text-slate-400 flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-red-500" />
                    Threat Intel
                  </h3>
                  <span className={`px-2 py-1 rounded text-[10px] font-bold ${flaggedLogs.length > 0 ? 'bg-red-500/20 text-red-400' : 'bg-emerald-500/20 text-emerald-400'}`}>
                    {flaggedLogs.length} DETECTIONS
                  </span>
                </div>
                
                <div className="flex-1 overflow-y-auto pr-2 space-y-2 max-h-[300px]">
                  {flaggedLogs.length > 0 ? flaggedLogs.map((log, i) => {
                    let detailsStr = "";
                    try {
                      const data = JSON.parse(log.event_data);
                      detailsStr = data.name ? `${data.name} (PID: ${data.pid})` : log.event_data;
                    } catch {
                      detailsStr = log.event_data;
                    }
                    return (
                      <div key={i} className="p-3 bg-red-950/20 border border-red-900/30 rounded-lg">
                        <p className="text-[10px] font-mono text-red-400/70 mb-1">{new Date(log.timestamp + 'Z').toLocaleString()}</p>
                        <p className="text-sm text-red-200 font-mono break-all">{detailsStr}</p>
                      </div>
                    );
                  }) : (
                    <div className="flex flex-col items-center justify-center h-full text-center p-4">
                      <CheckCircle2 className="h-12 w-12 text-emerald-500/30 mb-3" />
                      <p className="text-sm text-emerald-400 font-medium">No Threats Detected</p>
                      <p className="text-xs text-slate-500 mt-1">Endpoint is running securely</p>
                    </div>
                  )}
                </div>
              </div>
            </div>

          </div>
        </section>

        {/* Browser & Clipboard History */}
        <section className="mb-12 grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Browser History */}
          <div className="p-5 rounded-xl border border-slate-800 bg-[#1e293b] flex flex-col h-[400px]">
            <h3 className="text-xs font-bold uppercase tracking-[0.2em] text-slate-400 mb-4 flex items-center gap-2">
              <Globe className="h-4 w-4 text-emerald-500" />
              Browser History
            </h3>
            <div className="flex-1 overflow-y-auto pr-2 space-y-2">
              {browserLogs.length > 0 ? browserLogs.map((log, i) => {
                let url = "";
                let title = "";
                try {
                  const data = JSON.parse(log.event_data);
                  url = data.url || data.link || log.event_data;
                  title = data.title || "";
                } catch {
                  url = log.event_data;
                }
                return (
                  <div key={i} className="p-3 bg-slate-800/50 rounded-lg border border-slate-700/50">
                    <p className="text-[10px] font-mono text-slate-500 mb-1">{new Date(log.timestamp + 'Z').toLocaleString()}</p>
                    {title && <p className="text-sm text-slate-300 font-medium truncate mb-1">{title}</p>}
                    <a href={url} target="_blank" rel="noopener noreferrer" className="text-xs text-emerald-400/80 font-mono truncate block hover:underline">
                      {url}
                    </a>
                  </div>
                );
              }) : (
                <div className="flex flex-col items-center justify-center h-full text-center">
                  <Globe className="h-10 w-10 text-slate-700 mb-2" />
                  <p className="text-sm text-slate-500">No browser history tracked</p>
                </div>
              )}
            </div>
          </div>

          {/* Clipboard History */}
          <div className="p-5 rounded-xl border border-slate-800 bg-[#1e293b] flex flex-col h-[400px]">
            <h3 className="text-xs font-bold uppercase tracking-[0.2em] text-slate-400 mb-4 flex items-center gap-2">
              <ClipboardList className="h-4 w-4 text-purple-400" />
              Clipboard History
            </h3>
            <div className="flex-1 overflow-y-auto pr-2 space-y-2">
              {clipboardLogs.length > 0 ? clipboardLogs.map((log, i) => {
                let clipboardText = "";
                try {
                  const data = JSON.parse(log.event_data);
                  clipboardText = data.text || data.clipboard || log.event_data;
                } catch {
                  clipboardText = log.event_data;
                }
                return (
                  <div key={i} className="p-3 bg-slate-800/50 rounded-lg border border-slate-700/50">
                    <p className="text-[10px] font-mono text-slate-500 mb-1">{new Date(log.timestamp + 'Z').toLocaleString()}</p>
                    <p className="text-sm text-slate-300 font-mono break-all whitespace-pre-wrap line-clamp-3">
                      {clipboardText}
                    </p>
                  </div>
                );
              }) : (
                <div className="flex flex-col items-center justify-center h-full text-center">
                  <ClipboardList className="h-10 w-10 text-slate-700 mb-2" />
                  <p className="text-sm text-slate-500">No clipboard data tracked</p>
                </div>
              )}
            </div>
          </div>
        </section>

        {/* Footer */}
        <div className="mt-16 pt-6 border-t border-slate-800 text-center text-xs font-mono text-slate-600">
          <p>OMNIGUARD ENDPOINT MANAGEMENT SYSTEM</p>
          <p>CONFIDENTIAL REPORT</p>
        </div>
      </div>
    </div>
  );
}
