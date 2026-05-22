import { useEffect, useState } from "react";
import { Maximize2, Loader2, AlertCircle } from "lucide-react";
import { fetchAgentLogs } from "../services/api";

const badgeStyles = {
	Keystroke: "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/40",
	Clipboard: "bg-cyan-500/15 text-cyan-300 ring-1 ring-cyan-500/40",
	Process: "bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/40",
	Network: "bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/40",
};

function LogRow({ log, formatTimestamp }) {
	return (
		<tr className="transition hover:bg-slate-50 dark:hover:bg-slate-900/50">
			<td className="px-4 py-3 font-semibold text-slate-900 dark:text-slate-200">{log.id}</td>
			<td className="px-4 py-3 text-slate-600 dark:text-slate-400">{formatTimestamp(log.timestamp)}</td>
			<td className="px-4 py-3">
				<span
					className={`inline-flex items-center rounded-full px-3 py-1 text-xs font-semibold uppercase tracking-[0.18em] ${badgeStyles[log.event_type] || "bg-slate-100 dark:bg-slate-500/15 text-slate-600 dark:text-slate-300 ring-1 ring-slate-200 dark:ring-slate-500/40"}`}
				>
					{log.event_type}
				</span>
			</td>
			<td className="px-4 py-3 text-slate-600 dark:text-slate-400">{log.event_data}</td>
		</tr>
	);
}

export default function LogsTable({ onFullScreen, isFullScreen }) {
	const [logs, setLogs] = useState([]);
	const [hasError, setHasError] = useState(false);
	const [isLoading, setIsLoading] = useState(true);
	const agentId = 1;

	useEffect(() => {
		let isMounted = true;

		const getLogs = async () => {
			if (!agentId) return;
			try {
				const data = await fetchAgentLogs(agentId);
				if (isMounted) {
					setLogs(Array.isArray(data) ? data : []);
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

		getLogs();
		const intervalId = setInterval(getLogs, 2000);

		return () => {
			isMounted = false;
			clearInterval(intervalId);
		};
	}, [agentId]);

	const formatTimestamp = (value) => {
		const parsed = new Date(value);
		return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
	};

	return (
		<section className={`flex flex-col ${isFullScreen ? 'h-full' : 'h-[400px]'} rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] p-6 shadow-[0_0_45px_rgba(15,23,42,0.35)]`}>
			<div className="flex items-center justify-between gap-4 shrink-0">
				<div>
					<p className="text-xs font-semibold uppercase tracking-[0.3em] text-slate-500 dark:text-slate-400">Intercepted Logs</p>
					<h2 className="mt-2 text-lg font-semibold text-slate-900 dark:text-slate-100">Live Capture Stream</h2>
				</div>
				<div className="flex items-center gap-3">
					<span className="rounded-full border border-emerald-500/40 bg-emerald-500/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-emerald-300">
						Channel Active
					</span>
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

			<div className="mt-6 flex-1 overflow-y-auto rounded-xl border border-slate-200 dark:border-slate-800 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-slate-50 dark:[&::-webkit-scrollbar-track]:bg-slate-900 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-slate-300 dark:[&::-webkit-scrollbar-thumb]:bg-slate-700">
				<table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800 text-left text-sm relative">
					<thead className="bg-slate-50 dark:bg-slate-900/60 text-xs uppercase tracking-[0.2em] text-slate-500 dark:text-slate-400 sticky top-0 z-10">
						<tr>
							<th className="px-4 py-3 font-semibold">Log ID</th>
							<th className="px-4 py-3 font-semibold">Timestamp</th>
							<th className="px-4 py-3 font-semibold">Type</th>
							<th className="px-4 py-3 font-semibold">Event Data</th>
						</tr>
					</thead>
					<tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-600 dark:text-slate-300">
						{isLoading && logs.length === 0 ? (
							<tr>
								<td colSpan={4} className="px-4 py-8 text-center">
									<div className="flex flex-col items-center justify-center text-slate-500 dark:text-slate-400">
										<Loader2 className="h-6 w-6 animate-spin text-emerald-500 mb-2" />
										<span className="text-sm">Establishing secure connection...</span>
									</div>
								</td>
							</tr>
						) : hasError && logs.length === 0 ? (
							<tr>
								<td colSpan={4} className="px-4 py-8 text-center text-sm text-red-500 dark:text-red-400">
									<div className="flex flex-col items-center justify-center">
										<AlertCircle className="h-6 w-6 mb-2" />
										<span>Failed to establish connection. Retrying...</span>
									</div>
								</td>
							</tr>
						) : logs.length === 0 ? (
							<tr>
								<td colSpan={4} className="px-4 py-6 text-center text-sm text-slate-500 dark:text-slate-400">
									Listening for incoming events...
								</td>
							</tr>
						) : (
							logs.map((log) => (
								<LogRow key={log.id} log={log} formatTimestamp={formatTimestamp} />
							))
						)}
					</tbody>
				</table>
			</div>
		</section>
	);
}
