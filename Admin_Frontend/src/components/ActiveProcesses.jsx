import { useEffect, useState } from "react";
import { Maximize2, Loader2, AlertCircle } from "lucide-react";
import { fetchAgentProcesses, killProcess } from "../services/api";

function ProcessRow({ app, onKill, isKilling }) {
	return (
		<tr className="transition hover:bg-slate-50 dark:hover:bg-slate-800/30">
			<td className="px-4 py-3 text-slate-900 dark:text-slate-100">{app.name || app.processName || app.process_name}</td>
			<td className="px-4 py-3 text-slate-600 dark:text-slate-400">{app.pid}</td>
			<td className="px-4 py-3 text-slate-600 dark:text-slate-400">{app.memUsage || app.memoryUsage || app.memory_usage || "Unknown"}</td>
			<td className="px-4 py-3">
				<button
					type="button"
					onClick={() => onKill(app.pid)}
					disabled={isKilling}
					className="rounded-md border border-red-200 dark:border-red-900/50 bg-red-50 dark:bg-red-950/30 px-3 py-2 text-xs font-semibold uppercase tracking-[0.2em] text-red-600 dark:text-red-400 transition hover:bg-red-100 dark:hover:bg-red-900/50 hover:text-red-700 dark:hover:text-red-200 hover:shadow-[0_0_18px_rgba(239,68,68,0.35)] disabled:opacity-50 disabled:cursor-not-allowed"
				>
					{isKilling ? "KILLING..." : "KILL PROCESS"}
				</button>
			</td>
		</tr>
	);
}

export default function ActiveProcesses({ agentId, onFullScreen, isFullScreen }) {
	const [processes, setProcesses] = useState([]);
	const [isLoading, setIsLoading] = useState(true);
	const [hasError, setHasError] = useState(false);
	const [killingPid, setKillingPid] = useState(null);
	// agentId is passed as prop from parent route

	useEffect(() => {
		let isMounted = true;

		const getProcesses = async () => {
			if (!agentId) return;
			try {
				const data = await fetchAgentProcesses(agentId);
				if (isMounted) {
					setProcesses(Array.isArray(data) ? data : []);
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

		getProcesses();
		const intervalId = setInterval(getProcesses, 2000);

		return () => {
			isMounted = false;
			clearInterval(intervalId);
		};
	}, [agentId]);

	const handleKillProcess = async (pid) => {
		if (!pid) return;
		try {
			setKillingPid(pid);
			await killProcess(pid, agentId);
			// Optimistically remove the process from the list
			setProcesses((prev) => prev.filter((p) => p.pid !== pid));
		} catch (error) {
			console.error("Failed to kill process", error);
		} finally {
			setKillingPid(null);
		}
	};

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
						{isLoading && processes.length === 0 ? (
							<tr>
								<td colSpan={4} className="px-4 py-8 text-center">
									<div className="flex flex-col items-center justify-center text-slate-500 dark:text-slate-400">
										<Loader2 className="h-6 w-6 animate-spin text-emerald-500 mb-2" />
										<span className="text-sm">Fetching live process list...</span>
									</div>
								</td>
							</tr>
						) : hasError && processes.length === 0 ? (
							<tr>
								<td colSpan={4} className="px-4 py-8 text-center text-sm text-red-500 dark:text-red-400">
									<div className="flex flex-col items-center justify-center">
										<AlertCircle className="h-6 w-6 mb-2" />
										<span>Failed to fetch process list. Retrying...</span>
									</div>
								</td>
							</tr>
						) : processes.length === 0 ? (
							<tr>
								<td colSpan={4} className="px-4 py-6 text-center text-sm text-slate-500 dark:text-slate-400">
									No active processes found.
								</td>
							</tr>
						) : (
							processes.map((app) => (
								<ProcessRow 
									key={app.pid} 
									app={app} 
									onKill={handleKillProcess} 
									isKilling={killingPid === app.pid} 
								/>
							))
						)}
					</tbody>
				</table>
			</div>
		</section>
	);
}