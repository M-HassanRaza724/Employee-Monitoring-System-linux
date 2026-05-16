import { Maximize2 } from "lucide-react";
import { useState } from "react";

export default function CommandTerminal({ onFullScreen, isFullScreen }) {
	const [input, setInput] = useState("");
	const [history, setHistory] = useState([
		"System initialized. Secure connection established.",
		"Waiting for remote commands..."
	]);

	const handleKeyDown = (e) => {
		if (e.key === "Enter" && input.trim() !== "") {
			setHistory((prev) => [...prev, `> ${input}`, `Command '${input}' recognized. Execution pending...`]);
			setInput("");
		}
	};

	return (
		<section className={`flex flex-col ${isFullScreen ? 'h-full' : 'h-[400px]'} rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0f172a] shadow-[0_0_40px_rgba(15,23,42,0.55)] overflow-hidden`}>
			<div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50 px-6 py-4 shrink-0">
				<div>
					<p className="text-xs font-semibold uppercase tracking-[0.35em] text-slate-500 dark:text-slate-400">Remote Shell</p>
					<h2 className="mt-2 text-xl font-semibold text-slate-900 dark:text-slate-100">Command Terminal</h2>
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

			<div className="flex-1 flex flex-col bg-slate-950 dark:bg-black p-4 font-mono text-sm text-emerald-500 overflow-y-auto [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-slate-900 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-emerald-900/50">
				<div className="flex-1 flex flex-col justify-end space-y-1">
					{history.map((line, idx) => (
						<div key={idx} className={`${line.startsWith('>') ? 'text-emerald-300' : 'text-emerald-500/80'}`}>
							{line}
						</div>
					))}
				</div>
				<div className="mt-2 flex items-center gap-2 text-emerald-400">
					<span>{'>'}</span>
					<input
						type="text"
						value={input}
						onChange={(e) => setInput(e.target.value)}
						onKeyDown={handleKeyDown}
						className="flex-1 bg-transparent outline-none focus:ring-0 text-emerald-400 caret-emerald-400 placeholder:text-emerald-800"
						placeholder="Enter command..."
						spellCheck="false"
						autoComplete="off"
					/>
				</div>
			</div>
		</section>
	);
}
