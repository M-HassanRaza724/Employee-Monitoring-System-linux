export default function ActiveProcesses() {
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
	];

	return (
		<section className="rounded-2xl border border-slate-700 bg-slate-800 p-6 shadow-[0_0_40px_rgba(15,23,42,0.55)]">
			<div className="mb-5 flex items-center justify-between gap-4">
				<div>
					<p className="text-xs font-semibold uppercase tracking-[0.35em] text-slate-500">Process Watch</p>
					<h2 className="mt-2 text-xl font-semibold text-slate-100">Active Processes</h2>
				</div>
				<div className="rounded-full border border-red-500/30 bg-red-500/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-red-300">
					Destructive Controls
				</div>
			</div>

			<div className="overflow-hidden rounded-xl border border-slate-700">
				<table className="min-w-full divide-y divide-slate-700 text-left text-sm">
					<thead className="bg-slate-900 text-xs uppercase tracking-[0.2em] text-slate-400">
						<tr>
							<th className="px-4 py-3 font-semibold">Process Name</th>
							<th className="px-4 py-3 font-semibold">PID</th>
							<th className="px-4 py-3 font-semibold">Memory Usage</th>
							<th className="px-4 py-3 font-semibold">Action</th>
						</tr>
					</thead>
					<tbody className="divide-y divide-slate-700 text-slate-300">
						{mahmadc_activeApps.map((app) => (
							<tr key={app.pid} className="transition hover:bg-slate-700">
								<td className="px-4 py-3 text-slate-100">{app.name}</td>
								<td className="px-4 py-3 text-slate-400">{app.pid}</td>
								<td className="px-4 py-3 text-slate-400">{app.memUsage}</td>
								<td className="px-4 py-3">
									<button
										type="button"
										className="rounded-md border border-red-500 bg-slate-900 px-3 py-2 text-xs font-semibold uppercase tracking-[0.2em] text-red-500 transition hover:bg-red-900 hover:text-red-200 hover:shadow-[0_0_18px_rgba(239,68,68,0.35)]"
									>
										KILL PROCESS
									</button>
								</td>
							</tr>
						))}
					</tbody>
				</table>
			</div>
		</section>
	);
}