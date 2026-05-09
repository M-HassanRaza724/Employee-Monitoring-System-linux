const logs = [
	{
		id: "LOG-1042",
		timestamp: "2026-05-09 09:14:22",
		logType: "Keystroke",
		sourceIp: "10.42.18.91",
		dataSnippet: "login attempt: admin@corp.local / P@ssw0rd!",
	},
	{
		id: "LOG-1043",
		timestamp: "2026-05-09 09:16:03",
		logType: "Clipboard",
		sourceIp: "10.42.18.91",
		dataSnippet: "copied: C:\\Users\\saad\\Documents\\finance\\q2_budget.xlsx",
	},
	{
		id: "LOG-1044",
		timestamp: "2026-05-09 09:18:47",
		logType: "Process",
		sourceIp: "10.42.18.91",
		dataSnippet: "spawned: powershell.exe -ExecutionPolicy Bypass -File .\\sync.ps1",
	},
	{
		id: "LOG-1045",
		timestamp: "2026-05-09 09:21:10",
		logType: "Network",
		sourceIp: "10.42.18.91",
		dataSnippet: "outbound: 172.16.30.12:443 -> updates.corp-sync.net",
	},
	{
		id: "LOG-1046",
		timestamp: "2026-05-09 09:25:32",
		logType: "Clipboard",
		sourceIp: "10.42.18.91",
		dataSnippet: "copied: ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQDh...",
	},
	{
		id: "LOG-1047",
		timestamp: "2026-05-09 09:27:58",
		logType: "Keystroke",
		sourceIp: "10.42.18.91",
		dataSnippet: "typed: \"vpn.corp.local\" / token=9f83a2c7",
	},
];

const badgeStyles = {
	Keystroke: "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/40",
	Clipboard: "bg-cyan-500/15 text-cyan-300 ring-1 ring-cyan-500/40",
	Process: "bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/40",
	Network: "bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/40",
};

export default function LogsTable() {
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
							<th className="px-4 py-3 font-semibold">Source IP</th>
							<th className="px-4 py-3 font-semibold">Data Snippet</th>
						</tr>
					</thead>
					<tbody className="divide-y divide-slate-800 text-slate-300">
						{logs.map((log) => (
							<tr key={log.id} className="transition hover:bg-slate-900/50">
								<td className="px-4 py-3 font-semibold text-slate-200">{log.id}</td>
								<td className="px-4 py-3 text-slate-400">{log.timestamp}</td>
								<td className="px-4 py-3">
									<span
										className={`inline-flex items-center rounded-full px-3 py-1 text-xs font-semibold uppercase tracking-[0.18em] ${badgeStyles[log.logType]}`}
									>
										{log.logType}
									</span>
								</td>
								<td className="px-4 py-3 text-slate-300">{log.sourceIp}</td>
								<td className="px-4 py-3 text-slate-400">{log.dataSnippet}</td>
							</tr>
						))}
					</tbody>
				</table>
			</div>
		</section>
	);
}
