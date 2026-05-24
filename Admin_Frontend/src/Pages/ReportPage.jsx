import React, { useState, useEffect } from 'react';
import { AlertTriangle, Shield, CheckCircle2, FileText, Terminal, Clock, Server, Monitor } from 'lucide-react';
import { fetchGlobalStats, fetchGlobalFlaggedProcesses, fetchNotifications, fetchMonitoredAgents } from '../services/api';
import axios from 'axios';

// Get API base URL the same way api.js does
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

export default function ReportPage() {
  const [stats, setStats] = useState(null);
  const [flagged, setFlagged] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [commands, setCommands] = useState([]);
  const [agents, setAgents] = useState([]);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    const fetchData = async () => {
      try {
        const [statsData, flaggedData, notifData, agentsData, historyRes] = await Promise.all([
          fetchGlobalStats(),
          fetchGlobalFlaggedProcesses(),
          fetchNotifications(),
          fetchMonitoredAgents(),
          axios.get(`${API_BASE_URL}/api/remote-commands/history?limit=50`).then(res => res.data)
        ]);
        
        setStats(statsData);
        setFlagged(Array.isArray(flaggedData) ? flaggedData : []);
        setNotifications(Array.isArray(notifData) ? notifData : []);
        setAgents(Array.isArray(agentsData) ? agentsData : []);
        setCommands(historyRes.commands || []);
      } catch (err) {
        console.error("Failed to fetch report data", err);
      } finally {
        setIsLoading(false);
      }
    };
    fetchData();
  }, []);

  const handlePrint = () => {
    const originalTitle = document.title;
    document.title = `Global_Security_Report_${new Date().toISOString().split('T')[0]}`;
    window.print();
    document.title = originalTitle;
  };

  if (isLoading) {
    return (
      <div className="flex h-full items-center justify-center bg-[#0f172a]">
        <div className="text-cyan-500 animate-pulse font-mono tracking-widest uppercase">
          Compiling Global Intelligence Report...
        </div>
      </div>
    );
  }

  // ---------------------------------------------------------
  // DATA PROCESSING
  // ---------------------------------------------------------
  
  const unreadAlerts = notifications.filter(n => !n.isRead).length;
  
  // 1. Health Scorecard Logic
  const penalty = (flagged.length * 5) + (unreadAlerts * 2);
  const healthScore = Math.max(0, 100 - penalty);
  const systemPosture = healthScore >= 90 ? 'SECURE' : healthScore >= 70 ? 'ELEVATED RISK' : 'CRITICAL RISK';
  const postureColor = 
    systemPosture === 'SECURE' ? 'text-emerald-500 border-emerald-500/30 bg-emerald-500/10' : 
    systemPosture === 'ELEVATED RISK' ? 'text-amber-500 border-amber-500/30 bg-amber-500/10' :
    'text-red-500 border-red-500/30 bg-red-500/10';

  // 2. Top Offenders Leaderboard Logic
  const offendersMap = flagged.reduce((acc, curr) => {
    const key = curr.agent_hostname || curr.agent_id;
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  const topOffenders = Object.entries(offendersMap)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 5);

  // 3. Agent Roll Call & Compliance Drift Logic
  const cutoff25s = new Date(Date.now() - 25 * 1000);
  const cutoff24h = new Date(Date.now() - 24 * 60 * 60 * 1000);
  
  const processedAgents = agents.map(agent => {
    let lastSeenDate = null;
    let isOnline = false;
    let isDrifted = false;
    
    if (agent.last_seen) {
      const raw = agent.last_seen;
      const normalized = /[Zz]|[+-]\d{2}:\d{2}$/.test(raw) ? raw : raw + 'Z';
      lastSeenDate = new Date(normalized);
      isOnline = !Number.isNaN(lastSeenDate.getTime()) && lastSeenDate >= cutoff25s;
      isDrifted = Number.isNaN(lastSeenDate.getTime()) || lastSeenDate < cutoff24h;
    } else {
      isDrifted = true;
    }
    
    return { ...agent, isOnline, isDrifted, lastSeenDate };
  });

  const driftedAgents = processedAgents.filter(a => a.isDrifted);

  // ---------------------------------------------------------
  // RENDER
  // ---------------------------------------------------------

  return (
    <div className="min-h-screen bg-[#0f172a] text-slate-200 font-sans print:bg-[#0f172a] print:text-slate-200" id="report-container">
      {/* Hide print button when printing */}
      <div className="mb-8 flex justify-end print:hidden p-8 pb-0">
        <button 
          onClick={handlePrint}
          className="flex items-center gap-2 rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-cyan-500 focus:ring-2 focus:ring-cyan-500 focus:outline-none"
        >
          <FileText className="h-4 w-4" />
          Download PDF
        </button>
      </div>

      <table className="w-full">
        {/* Repeating Header for Print */}
        <thead className="hidden print:table-header-group">
          <tr>
            <td>
              <div className="text-cyan-500 font-mono text-xs border-b border-slate-800 pb-2 mb-6">
                OMNIGUARD GLOBAL INTELLIGENCE REPORT - {new Date().toLocaleDateString()}
              </div>
            </td>
          </tr>
        </thead>
        
        <tbody>
          <tr>
            <td>
              <div className="p-8 pt-0 print:p-0">
                {/* Report Header (First Page Only) */}
                <div className="border-b-2 border-slate-800 pb-6 mb-8 flex items-end justify-between">
                  <div>
                    <h1 className="text-3xl font-bold tracking-widest text-emerald-400 drop-shadow-[0_0_8px_rgba(16,185,129,0.5)]">
                      OMNIGUARD
                    </h1>
                    <h2 className="mt-2 text-lg font-mono text-slate-400 uppercase tracking-widest">
                      Automated Threat Intelligence Report
                    </h2>
                  </div>
                  <div className="text-right font-mono text-sm text-slate-500">
                    <p>Generated: {new Date().toLocaleString()}</p>
                    <p>Classification: RESTRICTED // INTERNAL</p>
                  </div>
                </div>

                {/* Executive Summary */}
                <section className="mb-12 page-break-safe">
                  <h3 className="text-sm font-bold uppercase tracking-[0.2em] text-cyan-500 mb-4 flex items-center gap-2">
                    <Shield className="h-4 w-4" />
                    Executive Summary
                  </h3>
                  <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                    <div className={`col-span-1 md:col-span-2 p-6 rounded-lg border ${postureColor} flex justify-between items-center`}>
                      <div>
                        <p className="text-xs font-mono uppercase opacity-70">Fleet Health Score</p>
                        <p className="text-4xl font-bold tracking-wider mt-2">{healthScore}%</p>
                        <p className="text-sm font-mono mt-1 opacity-80">{systemPosture}</p>
                      </div>
                      {systemPosture === 'SECURE' ? <Shield className="h-12 w-12 opacity-50" /> : <AlertTriangle className="h-12 w-12 opacity-50" />}
                    </div>
                    <div className="p-6 rounded-lg border border-slate-800 bg-[#1e293b]">
                      <p className="text-xs font-mono uppercase text-slate-400">Total Endpoints</p>
                      <p className="text-3xl font-bold text-slate-100 mt-2">{stats?.total_agents || 0}</p>
                    </div>
                    <div className="p-6 rounded-lg border border-slate-800 bg-[#1e293b]">
                      <p className="text-xs font-mono uppercase text-slate-400">Active Endpoints</p>
                      <p className="text-3xl font-bold text-emerald-400 mt-2">{stats?.online_agents || 0}</p>
                    </div>
                  </div>
                </section>

                {/* Compliance & Drift Analysis */}
                <section className="mb-12 page-break-safe">
                  <h3 className="text-sm font-bold uppercase tracking-[0.2em] text-cyan-500 mb-4 flex items-center gap-2">
                    <Monitor className="h-4 w-4" />
                    Compliance & Agent Drift Analysis
                  </h3>
                  {driftedAgents.length > 0 ? (
                    <div className="border border-red-500/30 bg-red-500/10 rounded-lg p-4">
                      <h4 className="text-red-400 font-bold mb-2 flex items-center gap-2"><AlertTriangle className="h-4 w-4" /> Non-Compliant / Drifted Agents (Offline &gt; 24h)</h4>
                      <ul className="list-disc list-inside text-sm text-slate-300">
                        {driftedAgents.map(a => (
                          <li key={a.id}>{a.hostname || a.ip_address} — Last seen: {a.lastSeenDate ? a.lastSeenDate.toLocaleString() : 'Never'}</li>
                        ))}
                      </ul>
                    </div>
                  ) : (
                    <div className="p-4 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 flex items-center gap-2 text-sm">
                      <CheckCircle2 className="h-4 w-4" />
                      All registered agents are compliant and have checked in within the last 24 hours.
                    </div>
                  )}
                </section>

                {/* Threat & Vulnerability Index */}
                <section className="mb-12">
                  <h3 className="text-sm font-bold uppercase tracking-[0.2em] text-cyan-500 mb-4 flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4" />
                    Threat & Vulnerability Index
                  </h3>
                  
                  <div className="space-y-8 grid grid-cols-1 md:grid-cols-2 gap-8 items-start">
                    
                    {/* Left Column: Top Offenders & Alerts */}
                    <div className="space-y-8 mt-0">
                      {/* Top Offenders Leaderboard */}
                      <div className="page-break-safe">
                        <h4 className="text-xs font-mono uppercase text-slate-400 mb-3 border-b border-slate-800 pb-2">Top Offenders Leaderboard</h4>
                        {topOffenders.length > 0 ? (
                          <table className="w-full text-left text-sm">
                            <thead className="bg-[#1e293b] text-slate-400 font-mono text-xs uppercase">
                              <tr>
                                <th className="p-3 rounded-tl-lg">Rank</th>
                                <th className="p-3">Agent</th>
                                <th className="p-3 rounded-tr-lg text-right">Flagged Count</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800 border border-slate-800 rounded-b-lg block w-full table-row-group">
                              {topOffenders.map(([hostname, count], i) => (
                                <tr key={hostname} className="hover:bg-slate-800/50">
                                  <td className="p-3 text-slate-500 font-mono">#{i + 1}</td>
                                  <td className="p-3 font-medium text-slate-300">{hostname}</td>
                                  <td className="p-3 text-right text-red-400 font-bold">{count}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        ) : (
                          <div className="text-sm text-slate-500 font-mono">No offenders detected.</div>
                        )}
                      </div>

                      {/* Security Alerts */}
                      <div>
                        <h4 className="text-xs font-mono uppercase text-slate-400 mb-3 border-b border-slate-800 pb-2">Recent Security Alerts</h4>
                        {notifications.length > 0 ? (
                          <ul className="space-y-2 border border-slate-800 rounded-lg overflow-hidden">
                            {notifications.slice(0, 8).map((notif, i) => (
                              <li key={notif.id || i} className="p-3 bg-[#1e293b] border-b border-slate-800 last:border-0 flex items-start gap-4 page-break-safe">
                                <span className="text-slate-500 mt-0.5"><AlertTriangle className="h-4 w-4" /></span>
                                <div>
                                  <p className="text-sm text-slate-300">{notif.message}</p>
                                  <p className="text-xs text-slate-500 font-mono mt-1">{new Date(notif.timestamp + 'Z').toLocaleString()}</p>
                                </div>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <div className="text-sm text-slate-500 font-mono">No recent security alerts recorded.</div>
                        )}
                      </div>
                    </div>

                    {/* Right Column: Flagged Processes */}
                    <div>
                      <h4 className="text-xs font-mono uppercase text-slate-400 mb-3 border-b border-slate-800 pb-2">Active Flagged Processes</h4>
                      {flagged.length > 0 ? (
                        <table className="w-full text-left text-sm border border-slate-800 rounded-lg">
                          <thead className="bg-[#1e293b] text-slate-400 font-mono text-xs uppercase">
                            <tr>
                              <th className="p-3 rounded-tl-lg">Agent</th>
                              <th className="p-3">Process Name</th>
                              <th className="p-3 rounded-tr-lg text-right">Detected At</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-800">
                            {flagged.map((proc, i) => (
                              <tr key={i} className="hover:bg-slate-800/50 page-break-safe">
                                <td className="p-3 font-medium text-slate-300">{proc.agent_hostname || proc.agent_id.substring(0,8)}</td>
                                <td className="p-3 text-red-400 font-mono">{proc.process_name} <span className="text-slate-500 text-xs">({proc.pid})</span></td>
                                <td className="p-3 text-right text-slate-500 font-mono text-xs">{new Date(proc.timestamp + 'Z').toLocaleString()}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      ) : (
                        <div className="p-4 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 flex items-center gap-2 text-sm">
                          <CheckCircle2 className="h-4 w-4" />
                          No flagged processes detected currently.
                        </div>
                      )}
                    </div>

                  </div>
                </section>

                {/* Agent Roll Call */}
                <section className="mb-12">
                  <h3 className="text-sm font-bold uppercase tracking-[0.2em] text-cyan-500 mb-4 flex items-center gap-2">
                    <Server className="h-4 w-4" />
                    Endpoint Roll Call
                  </h3>
                  <div className="border border-slate-800 rounded-lg overflow-hidden">
                    <table className="w-full text-left text-sm">
                      <thead className="bg-[#1e293b] text-slate-400 font-mono text-xs uppercase">
                        <tr>
                          <th className="p-3">Hostname</th>
                          <th className="p-3">IP Address</th>
                          <th className="p-3">Agent ID</th>
                          <th className="p-3 text-right">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800">
                        {processedAgents.map((agent) => (
                          <tr key={agent.id} className="hover:bg-slate-800/50 page-break-safe">
                            <td className="p-3 font-medium text-slate-300">{agent.hostname || "Unknown"}</td>
                            <td className="p-3 font-mono text-slate-400">{agent.ip_address || "—"}</td>
                            <td className="p-3 font-mono text-xs text-slate-500">{agent.id}</td>
                            <td className="p-3 text-right">
                              <span className={`px-2 py-0.5 rounded text-xs font-bold ${
                                agent.isOnline ? 'bg-emerald-500/20 text-emerald-400' : 'bg-slate-700 text-slate-400'
                              }`}>
                                {agent.isOnline ? 'ONLINE' : 'OFFLINE'}
                              </span>
                            </td>
                          </tr>
                        ))}
                        {processedAgents.length === 0 && (
                          <tr>
                            <td colSpan="4" className="p-6 text-center text-slate-500">No agents registered.</td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </section>

                {/* Admin Audit Trail */}
                <section className="mb-12">
                  <h3 className="text-sm font-bold uppercase tracking-[0.2em] text-cyan-500 mb-4 flex items-center gap-2">
                    <Terminal className="h-4 w-4" />
                    Administrative Audit Trail
                  </h3>
                  
                  <div className="border border-slate-800 rounded-lg overflow-hidden">
                    <h4 className="text-xs font-mono uppercase text-slate-400 bg-[#1e293b] p-3 border-b border-slate-800">Recent Remote Commands</h4>
                    {commands.length > 0 ? (
                      <table className="w-full text-left text-sm">
                        <thead className="bg-[#1e293b] text-slate-400 font-mono text-xs uppercase hidden">
                          <tr>
                            <th>Admin</th>
                            <th>Command</th>
                            <th>Target Agent</th>
                            <th>Status</th>
                            <th>Time</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {commands.map((cmd) => (
                            <tr key={cmd.id} className="hover:bg-slate-800/50 page-break-safe">
                              <td className="p-3 text-slate-300">{cmd.issued_by}</td>
                              <td className="p-3 font-mono text-cyan-400">{cmd.command_string}</td>
                              <td className="p-3 text-slate-400 text-xs font-mono">{cmd.agent_id.substring(0,8)}...</td>
                              <td className="p-3">
                                <span className={`px-2 py-0.5 rounded text-xs font-bold ${
                                  cmd.status === 'completed' ? 'bg-emerald-500/20 text-emerald-400' :
                                  cmd.status === 'pending' ? 'bg-amber-500/20 text-amber-400' :
                                  'bg-red-500/20 text-red-400'
                                }`}>
                                  {cmd.status.toUpperCase()}
                                </span>
                              </td>
                              <td className="p-3 text-right text-slate-500 font-mono text-xs">{new Date(cmd.issued_at).toLocaleString()}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    ) : (
                      <div className="p-4 text-sm text-slate-500 font-mono text-center">No remote commands issued recently.</div>
                    )}
                  </div>
                </section>
              </div>
            </td>
          </tr>
        </tbody>
        
        {/* Repeating Footer for Print */}
        <tfoot className="hidden print:table-footer-group">
          <tr>
            <td>
              <div className="text-slate-500 font-mono text-xs border-t border-slate-800 pt-3 mt-6 text-center">
                OMNIGUARD ENDPOINT MANAGEMENT SYSTEM &copy; {new Date().getFullYear()} — CONFIDENTIAL & PROPRIETARY
              </div>
            </td>
          </tr>
        </tfoot>
      </table>

      {/* Footer for non-print view */}
      <div className="mt-16 pt-6 border-t border-slate-800 text-center text-xs font-mono text-slate-600 print:hidden p-8 pt-0">
        <p>OMNIGUARD ENDPOINT MANAGEMENT SYSTEM</p>
        <p>CONFIDENTIAL REPORT</p>
      </div>

      {/* CSS overrides for print rendering to keep dark theme */}
      <style dangerouslySetInnerHTML={{__html: `
        @media print {
          /* Force dark theme everywhere */
          html, body, #root {
            background-color: #0f172a !important;
            color: #e2e8f0 !important;
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
          }
          
          /* Remove browser margins to prevent white borders */
          @page {
            margin: 0mm;
            size: auto;
          }

          /* Add safe padding back inside the container */
          body {
            padding: 15mm !important;
            background-color: #0f172a !important;
          }
          
          #report-container {
            background-color: #0f172a !important;
            min-height: 100vh !important;
          }
          
          /* Prevent elements from being cut in half horizontally */
          .page-break-safe {
            break-inside: avoid !important;
            page-break-inside: avoid !important;
          }
          
          tr, li {
            break-inside: avoid !important;
            page-break-inside: avoid !important;
          }

          /* Add safe padding back inside the container */
          #report-container {
            background-color: #0f172a !important;
            min-height: 100vh !important;
          }

          /* Hide scrollbars and extra overflow that might cause blank pages */
          body {
            overflow: visible !important;
          }
        }
      `}} />
    </div>
  );
}
