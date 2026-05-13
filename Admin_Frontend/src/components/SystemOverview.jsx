export default function SystemOverview() {
	const mahmadc_systemStatus = {
		status: "Online",
		ipAddress: "192.168.1.105",
		totalLogs: 15420,
	};

	const isOnline = mahmadc_systemStatus.status === "Online";

	const cards = [
		{
			title: "TARGET STATUS",
			value: mahmadc_systemStatus.status,
			valueClass: isOnline ? "text-green-400" : "text-red-500",
			accentClass: "border-l-green-400",
		},
		{
			title: "IP ADDRESS",
			value: mahmadc_systemStatus.ipAddress,
			valueClass: "text-blue-400",
			accentClass: "border-l-blue-400",
		},
		{
			title: "TOTAL LOGS",
			value: mahmadc_systemStatus.totalLogs.toLocaleString(),
			valueClass: "text-purple-400",
			accentClass: "border-l-purple-400",
		},
	];

	return (
		<section className="rounded-2xl border border-slate-800 bg-slate-900 p-6 text-slate-200 shadow-[0_0_40px_rgba(15,23,42,0.45)]">
			<div className="mb-6 flex items-center justify-between gap-4">
				<div>
					<p className="text-xs font-semibold uppercase tracking-[0.35em] text-slate-500">System Overview</p>
					<h2 className="mt-2 text-lg font-semibold text-slate-100">Command and Control Snapshot</h2>
				</div>
				<div className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-cyan-300">
					Live Feed
				</div>
			</div>

			<div className="grid grid-cols-1 gap-4 md:grid-cols-3">
				{cards.map((card) => (
					<div
						key={card.title}
						className={`rounded-2xl border border-slate-800 bg-black/80 p-5 shadow-inner shadow-black/30 ${card.accentClass} border-l-4`}
					>
						<p className="text-xs font-semibold uppercase tracking-[0.3em] text-slate-500">{card.title}</p>
						<p className={`mt-4 break-all text-3xl font-bold tracking-tight ${card.valueClass}`}>{card.value}</p>
					</div>
				))}
			</div>
		</section>
	);
}