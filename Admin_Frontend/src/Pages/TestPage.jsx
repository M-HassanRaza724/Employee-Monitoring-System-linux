import React from 'react';
import { Terminal, ShieldAlert, Activity } from 'lucide-react';

function TestPage() {
  return (
    <div className="min-h-screen bg-[#0a0a0c] flex items-center justify-center p-4 font-mono">
      
      {/* Main Container with Neon Border Glow */}
      <div className="relative max-w-2xl w-full bg-[#111114] border border-emerald-900/30 rounded-lg shadow-[0_0_50px_-12px_rgba(16,185,129,0.2)] overflow-hidden">
        
        {/* Top Decorative Bar */}
        <div className="bg-emerald-950/20 border-b border-emerald-900/30 px-4 py-2 flex items-center justify-between">
          <div className="flex gap-1.5">
            <div className="w-3 h-3 rounded-full bg-red-500/20 border border-red-500/50"></div>
            <div className="w-3 h-3 rounded-full bg-yellow-500/20 border border-yellow-500/50"></div>
            <div className="w-3 h-3 rounded-full bg-emerald-500/20 border border-emerald-500/50"></div>
          </div>
          <span className="text-[10px] text-emerald-500/50 uppercase tracking-widest">System_Auth_v2.4</span>
        </div>

        <div className="p-10 text-center">
          {/* Animated Pulse Icon */}
          <div className="flex justify-center mb-6">
            <div className="relative">
              <div className="absolute inset-0 bg-emerald-500 blur-2xl opacity-20 animate-pulse"></div>
              <Terminal className="w-16 h-16 text-emerald-500 relative z-10" />
            </div>
          </div>

          <h1 className="text-2xl font-bold text-white mb-3 tracking-tight">
            INITIALIZING <span className="text-emerald-500">WATCHDOG</span>
          </h1>
          
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/20 mb-6">
            <Activity className="w-3 h-3 text-emerald-500 animate-spin" />
            <span className="text-[11px] text-emerald-400 uppercase font-bold">Main Engine: Under Construction</span>
          </div>

          <p className="text-slate-400 text-sm leading-relaxed mb-8 max-w-sm mx-auto">
            We are currently engineering the core Windows kernel hooks. 
            Remote administration and monitoring modules are being integrated.
          </p>

          {/* Interactive "Hacker" Button */}
          <button className="group relative w-full py-4 bg-transparent border border-emerald-500/50 text-emerald-500 font-bold uppercase tracking-widest text-xs overflow-hidden transition-all hover:text-black">
            <span className="relative z-10">Access Command Center</span>
            <div className="absolute inset-0 bg-emerald-500 translate-y-full group-hover:translate-y-0 transition-transform duration-300"></div>
          </button>
          
          <p className="mt-6 text-[10px] text-slate-600">
            SECURE CONNECTION ESTABLISHED // PORT: 8000
          </p>
        </div>
      </div>
    </div>
  );
}

export default TestPage;