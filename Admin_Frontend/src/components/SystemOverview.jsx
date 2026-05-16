export default function SystemOverview({ systemName }) {
	const mahmadc_systemStatus = {
		status: "Online",
		ipAddress: systemName || "192.168.1.105",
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
			title: "SYSTEM NAME",
			value: mahmadc_systemStatus.ipAddress,
			valueClass: "text-blue-400",
			accentClass: "border-l-blue-400",
		},
		{
			title: "FLAGGED PROCESSES",
			value: mahmadc_systemStatus.totalLogs.toLocaleString(),
			valueClass: "text-red-500",
			accentClass: "border-l-red-500",
		},
	];

	return (
		<section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] p-4 text-slate-900 dark:text-slate-200 shadow-[0_0_40px_rgba(15,23,42,0.45)]">

			<div className="grid grid-cols-1 gap-4 md:grid-cols-3">
				{cards.map((card) => (
					<div
						key={card.title}
						className={`rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#090e17] px-4 py-3 shadow-sm dark:shadow-inner dark:shadow-black/30 ${card.accentClass} border-l-4 flex flex-col justify-center`}
					>
						<p className="text-[10px] font-semibold uppercase tracking-[0.3em] text-slate-500 dark:text-slate-400">{card.title}</p>
						<p className={`mt-1 break-all text-2xl font-bold tracking-tight ${card.valueClass}`}>{card.value}</p>
					</div>
				))}
			</div>
		</section>
	);
}