import { Maximize2 } from "lucide-react";

function ProcessRow({ app }) {
	return (
		<tr className="transition hover:bg-slate-50 dark:hover:bg-slate-800/30">
			<td className="px-4 py-3 text-slate-900 dark:text-slate-100">{app.name}</td>
			<td className="px-4 py-3 text-slate-600 dark:text-slate-400">{app.pid}</td>
			<td className="px-4 py-3 text-slate-600 dark:text-slate-400">{app.memUsage}</td>
			<td className="px-4 py-3">
				<button
					type="button"
					className="rounded-md border border-red-200 dark:border-red-900/50 bg-red-50 dark:bg-red-950/30 px-3 py-2 text-xs font-semibold uppercase tracking-[0.2em] text-red-600 dark:text-red-400 transition hover:bg-red-100 dark:hover:bg-red-900/50 hover:text-red-700 dark:hover:text-red-200 hover:shadow-[0_0_18px_rgba(239,68,68,0.35)]"
				>
					KILL PROCESS
				</button>
			</td>
		</tr>
	);
}

export default function ActiveProcesses({ onFullScreen, isFullScreen }) {
	const mahmadc_activeApps = [
		{
			pid: 4281,
			name: "AECO Tractors Management - Google Chrome",
			memUsage: "412.8 MB",
		},
		{
			pid: 9124,
			name: "System Monitor Agent",
			memUsage: "128.4 MB",
		},
		{
			pid: 3350,
			name: "Encrypted Sync Service",
			memUsage: "256.1 MB",
		},
		{
			pid: 7712,
			name: "Remote Access Gateway",
			memUsage: "98.6 MB",
		},
        {
			pid: 1423,
			name: "Windows Explorer",
			memUsage: "64.2 MB",
		},
        {
			pid: 8832,
			name: "Visual Studio Code",
			memUsage: "512.5 MB",
		},
	];

	return (
		<section className={`flex flex-col ${isFullScreen ? 'h-full' : 'h-[400px]'} rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] p-6 shadow-[0_0_40px_rgba(15,23,42,0.55)]`}>
			<div className="mb-5 flex items-center justify-between gap-4 shrink-0">
				<div>
					<p className="text-xs font-semibold uppercase tracking-[0.35em] text-slate-500 dark:text-slate-400">Process Watch</p>
					<h2 className="mt-2 text-xl font-semibold text-slate-900 dark:text-slate-100">Active Processes</h2>
				</div>
				<div className="flex items-center gap-3">
					<div className="rounded-full border border-red-500/30 bg-red-500/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-red-300">
						Destructive Controls
					</div>
					{!isFullScreen && (
						<button 
							className="text-red-500 hover:text-red-400 transition-colors" 
							title="Full Screen" 
							aria-label="Full Screen"
							onClick={onFullScreen}
						>
							<Maximize2 className="h-5 w-5" />
						</button>
					)}
				</div>
			</div>

			<div className="overflow-y-auto flex-1 rounded-xl border border-slate-200 dark:border-slate-800 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-slate-50 dark:[&::-webkit-scrollbar-track]:bg-slate-900 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-slate-300 dark:[&::-webkit-scrollbar-thumb]:bg-slate-700">
				<table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800 text-left text-sm relative">
					<thead className="bg-slate-50 dark:bg-slate-900/60 text-xs uppercase tracking-[0.2em] text-slate-500 dark:text-slate-400 sticky top-0 z-10">
						<tr>
							<th className="px-4 py-3 font-semibold">Process Name</th>
							<th className="px-4 py-3 font-semibold">PID</th>
							<th className="px-4 py-3 font-semibold">Memory Usage</th>
							<th className="px-4 py-3 font-semibold">Action</th>
						</tr>
					</thead>
					<tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-600 dark:text-slate-300">
						{mahmadc_activeApps.map((app) => (
							<ProcessRow key={app.pid} app={app} />
						))}
					</tbody>
				</table>
			</div>
		</section>
	);
}