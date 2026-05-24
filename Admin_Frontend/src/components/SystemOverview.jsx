import { useEffect, useState } from "react";
import { Loader2, AlertCircle } from "lucide-react";
import { fetchAgentStats } from "../services/api";

export default function SystemOverview({ systemName, agentId }) {
	const [stats, setStats] = useState(null);
	const [isLoading, setIsLoading] = useState(true);
	const [hasError, setHasError] = useState(false);

	useEffect(() => {
		let isMounted = true;

		const getStats = async () => {
			try {
				if (!agentId) {
					if (isMounted) {
						setIsLoading(false);
					}
					return;
				}
				const data = await fetchAgentStats(agentId);
				if (isMounted) {
					setStats(data);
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

		getStats();
		const intervalId = setInterval(getStats, 2000);

		return () => {
			isMounted = false;
			clearInterval(intervalId);
		};
	}, [agentId]);

	let isOnline = stats?.is_online;
	if (stats?.last_seen) {
		const raw = stats.last_seen;
		const normalized = /[Zz]|[+-]\d{2}:\d{2}$/.test(raw) ? raw : raw + 'Z';
		const lastSeenDate = new Date(normalized);
		const cutoff = new Date(Date.now() - 25 * 1000); // 25 seconds ago
		isOnline = !Number.isNaN(lastSeenDate.getTime()) && lastSeenDate >= cutoff;
	}
	const statusText = isOnline ? "Online" : "Offline";

	const cards = [
		{
			title: "TARGET STATUS",
			value: isLoading ? "Fetching..." : (hasError ? "Error" : statusText),
			valueClass: isLoading || hasError ? "text-slate-500 text-lg" : (isOnline ? "text-green-400" : "text-red-500"),
			accentClass: isLoading || hasError ? "border-l-slate-500" : (isOnline ? "border-l-green-400" : "border-l-red-500"),
		},
		{
			title: "SYSTEM NAME",
			value: isLoading ? "Fetching..." : (hasError ? "Error" : (stats?.hostname || stats?.ip_address || systemName || "Unknown")),
			valueClass: isLoading || hasError ? "text-slate-500 text-lg" : "text-blue-400",
			accentClass: isLoading || hasError ? "border-l-slate-500" : "border-l-blue-400",
		},
		{
			title: "FLAGGED PROCESSES",
			value: isLoading ? "Fetching..." : (hasError ? "Error" : (stats?.flagged_processes_count?.toLocaleString() || "0")),
			valueClass: isLoading || hasError ? "text-slate-500 text-lg" : "text-red-500",
			accentClass: isLoading || hasError ? "border-l-slate-500" : "border-l-red-500",
		},
	];

	return (
		<section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] p-4 text-slate-900 dark:text-slate-200 shadow-[0_0_40px_rgba(15,23,42,0.45)]">
			<div className="grid grid-cols-1 gap-4 md:grid-cols-3">
				{cards.map((card) => (
					<div
						key={card.title}
						className={`rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#090e17] px-4 py-3 shadow-sm dark:shadow-inner dark:shadow-black/30 ${card.accentClass} border-l-4 flex flex-col justify-center min-h-[80px]`}
					>
						<p className="text-[10px] font-semibold uppercase tracking-[0.3em] text-slate-500 dark:text-slate-400">{card.title}</p>
						<div className="mt-1 flex items-center gap-2">
							{isLoading && <Loader2 className="h-5 w-5 animate-spin text-slate-400" />}
							{hasError && <AlertCircle className="h-5 w-5 text-red-500" />}
							<p className={`break-all text-2xl font-bold tracking-tight ${card.valueClass}`}>
								{card.value}
							</p>
						</div>
					</div>
				))}
			</div>
		</section>
	);
}