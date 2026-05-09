import { useEffect, useState } from "react";

const badgeStyles = {
	Keystroke: "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/40",
	Clipboard: "bg-cyan-500/15 text-cyan-300 ring-1 ring-cyan-500/40",
	Process: "bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/40",
	Network: "bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/40",
};

export default function LogsTable() {
	const [logs, setLogs] = useState([]);
	const [hasError, setHasError] = useState(false);
	const agentId = 1;
	const endpoint = `http://localhost:8000/api/admin/logs/${agentId}`;

	useEffect(() => {
		let isMounted = true;

		const fetchLogs = async () => {
			try {
				const response = await fetch(endpoint);
				if (!response.ok) {
					throw new Error(`Request failed: ${response.status}`);
				}
				const data = await response.json();
				if (isMounted) {
					setLogs(Array.isArray(data) ? data : []);
					setHasError(false);
				}
			} catch (error) {
				if (isMounted) {
					setHasError(true);
					setLogs([]);
				}
			}
		};

		fetchLogs();
		const intervalId = setInterval(fetchLogs, 2000);

		return () => {
			isMounted = false;
			clearInterval(intervalId);
		};
	}, [endpoint]);

	const formatTimestamp = (value) => {
		const parsed = new Date(value);
		return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
	};

	return (
		<section className="rounded-2xl border border-slate-800 bg-slate-950/80 p-6 shadow-[0_0_45px_rgba(15,23,42,0.35)]">
			<div className="flex items-center justify-between">
				<div>
					<p className="text-xs font-semibold uppercase tracking-[0.3em] text-slate-500">Intercepted Logs</p>
					<h2 className="mt-2 text-lg font-semibold text-slate-100">Live Capture Stream</h2>
				</div>
				<span className="rounded-full border border-emerald-500/40 bg-emerald-500/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-emerald-300">
					Channel Active
				</span>
			</div>

			<div className="mt-6 overflow-hidden rounded-xl border border-slate-800">
				<table className="min-w-full divide-y divide-slate-800 text-left text-sm">
					<thead className="bg-slate-900/60 text-xs uppercase tracking-[0.2em] text-slate-400">
						<tr>
							<th className="px-4 py-3 font-semibold">Log ID</th>
							<th className="px-4 py-3 font-semibold">Timestamp</th>
							<th className="px-4 py-3 font-semibold">Type</th>
							<th className="px-4 py-3 font-semibold">Event Data</th>
						</tr>
					</thead>
					<tbody className="divide-y divide-slate-800 text-slate-300">
						{logs.length === 0 ? (
							<tr>
								<td colSpan={4} className="px-4 py-6 text-center text-sm text-slate-500">
									{hasError ? "Listening for incoming connections..." : "Listening for incoming connections..."}
								</td>
							</tr>
						) : (
							logs.map((log) => (
								<tr key={log.id} className="transition hover:bg-slate-900/50">
									<td className="px-4 py-3 font-semibold text-slate-200">{log.id}</td>
									<td className="px-4 py-3 text-slate-400">{formatTimestamp(log.timestamp)}</td>
									<td className="px-4 py-3">
										<span
											className={`inline-flex items-center rounded-full px-3 py-1 text-xs font-semibold uppercase tracking-[0.18em] ${badgeStyles[log.event_type] || "bg-slate-500/15 text-slate-300 ring-1 ring-slate-500/40"}`}
										>
											{log.event_type}
										</span>
									</td>
									<td className="px-4 py-3 text-slate-400">{log.event_data}</td>
								</tr>
							))
						)}
					</tbody>
				</table>
			</div>
		</section>
	);
}
